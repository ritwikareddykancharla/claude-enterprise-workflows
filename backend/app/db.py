"""Persistence layer supporting PostgreSQL (JSONB/TIMESTAMP) via DATABASE_URL and SQLite locally."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.config import settings
from backend.app.models import (
    DocumentPacket,
    JobCheckpointRecord,
    ParsedDocument,
    WorkflowRunResult,
)
from backend.app.sample_packets import get_seed_packets


class DatabaseStore:
    """Dual-backend store (PostgreSQL via DATABASE_URL / SQLite local default)."""

    def __init__(self, database_url: Optional[str] = None) -> None:
        self.database_url = database_url or os.getenv("DATABASE_URL", settings.database_url)
        self.is_postgres = self.database_url.startswith("postgres")
        self._lock = threading.Lock()
        self._sqlite_path = self._parse_sqlite_path(self.database_url) if not self.is_postgres else ""
        self._init_schema()
        self._seed_defaults()

    @staticmethod
    def _parse_sqlite_path(url: str) -> str:
        if url.startswith("sqlite:///"):
            return url[len("sqlite:///") :]
        if url.startswith("sqlite://"):
            return url[len("sqlite://") :]
        return url

    def _connect(self) -> Any:
        if self.is_postgres:
            try:
                import psycopg  # type: ignore

                return psycopg.connect(self.database_url)
            except ImportError:
                import psycopg2  # type: ignore

                return psycopg2.connect(self.database_url)
        if self._sqlite_path != ":memory:":
            Path(self._sqlite_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._sqlite_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _placeholder(self) -> str:
        return "%s" if self.is_postgres else "?"

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS packets (
                        packet_id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        domain TEXT NOT NULL,
                        description TEXT NOT NULL,
                        total_pages INTEGER NOT NULL,
                        documents_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS workflow_runs (
                        run_id TEXT PRIMARY KEY,
                        packet_id TEXT NOT NULL,
                        packet_title TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        model TEXT NOT NULL,
                        prompt_caching_enabled INTEGER NOT NULL,
                        cache_hit INTEGER NOT NULL,
                        obligations_count INTEGER NOT NULL,
                        contradictions_count INTEGER NOT NULL,
                        citation_accuracy_pct REAL NOT NULL,
                        rejected_claims INTEGER NOT NULL,
                        cost_usd REAL NOT NULL,
                        latency_ms REAL NOT NULL,
                        created_by TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        result_json TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS jobs (
                        job_id TEXT PRIMARY KEY,
                        packet_id TEXT NOT NULL,
                        title TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        model TEXT NOT NULL,
                        enable_prompt_caching INTEGER NOT NULL,
                        inject_ungrounded_probe INTEGER NOT NULL DEFAULT 0,
                        documents_json TEXT NOT NULL,
                        status TEXT NOT NULL,
                        created_by TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                # Exact checkpoint table required for resumable SSE streaming
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS job_checkpoints (
                        job_id TEXT NOT NULL,
                        step_name TEXT NOT NULL,
                        payload JSONB NOT NULL,
                        created_at TIMESTAMP NOT NULL,
                        PRIMARY KEY (job_id, step_name)
                    )
                    """
                    if self.is_postgres
                    else """
                    CREATE TABLE IF NOT EXISTS job_checkpoints (
                        job_id TEXT NOT NULL,
                        step_name TEXT NOT NULL,
                        payload TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        PRIMARY KEY (job_id, step_name)
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS audit_events (
                        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        run_id TEXT NOT NULL,
                        actor TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        detail_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                    if not self.is_postgres
                    else """
                    CREATE TABLE IF NOT EXISTS audit_events (
                        event_id SERIAL PRIMARY KEY,
                        run_id TEXT NOT NULL,
                        actor TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        detail_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.commit()
            finally:
                conn.close()

    def _seed_defaults(self) -> None:
        existing = {p.packet_id for p in self.list_packets()}
        for pkt in get_seed_packets():
            if pkt.packet_id not in existing:
                self.save_packet(pkt)

    # ------------------------------------------------------------------
    # Packets
    # ------------------------------------------------------------------
    def save_packet(self, packet: DocumentPacket) -> DocumentPacket:
        created_at = packet.created_at or datetime.now(timezone.utc).isoformat()
        pkt = packet.model_copy(update={"created_at": created_at})
        ph = self._placeholder()
        docs_json = json.dumps([d.model_dump() for d in pkt.documents])
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                if self.is_postgres:
                    cur.execute(
                        f"""
                        INSERT INTO packets (packet_id, title, domain, description, total_pages, documents_json, created_at)
                        VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})
                        ON CONFLICT (packet_id) DO UPDATE SET
                            title = EXCLUDED.title,
                            domain = EXCLUDED.domain,
                            description = EXCLUDED.description,
                            total_pages = EXCLUDED.total_pages,
                            documents_json = EXCLUDED.documents_json
                        """,
                        (
                            pkt.packet_id,
                            pkt.title,
                            pkt.domain,
                            pkt.description,
                            pkt.total_pages,
                            docs_json,
                            created_at,
                        ),
                    )
                else:
                    cur.execute(
                        f"""
                        INSERT OR REPLACE INTO packets
                            (packet_id, title, domain, description, total_pages, documents_json, created_at)
                        VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})
                        """,
                        (
                            pkt.packet_id,
                            pkt.title,
                            pkt.domain,
                            pkt.description,
                            pkt.total_pages,
                            docs_json,
                            created_at,
                        ),
                    )
                conn.commit()
            finally:
                conn.close()
        return pkt

    def list_packets(self) -> List[DocumentPacket]:
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    "SELECT packet_id, title, domain, description, total_pages, documents_json, created_at "
                    "FROM packets ORDER BY created_at DESC"
                )
                rows = cur.fetchall()
            finally:
                conn.close()
        return [
            DocumentPacket(
                packet_id=r[0],
                title=r[1],
                domain=r[2],
                description=r[3],
                total_pages=int(r[4]),
                documents=json.loads(r[5]),
                created_at=r[6],
            )
            for r in rows
        ]

    def get_packet(self, packet_id: str) -> Optional[DocumentPacket]:
        ph = self._placeholder()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    f"SELECT packet_id, title, domain, description, total_pages, documents_json, created_at "
                    f"FROM packets WHERE packet_id = {ph}",
                    (packet_id,),
                )
                r = cur.fetchone()
            finally:
                conn.close()
        if not r:
            return None
        return DocumentPacket(
            packet_id=r[0],
            title=r[1],
            domain=r[2],
            description=r[3],
            total_pages=int(r[4]),
            documents=json.loads(r[5]),
            created_at=r[6],
        )

    # ------------------------------------------------------------------
    # Jobs & Resumable Checkpoints (`job_checkpoints`)
    # ------------------------------------------------------------------
    def create_job(
        self,
        *,
        job_id: str,
        packet_id: str,
        title: str,
        provider: str,
        model: str,
        enable_prompt_caching: bool,
        documents: List[ParsedDocument],
        created_by: str,
        inject_ungrounded_probe: bool = False,
        status: str = "queued",
    ) -> Dict[str, Any]:
        created_at = datetime.now(timezone.utc).isoformat()
        docs_json = json.dumps([d.model_dump() for d in documents])
        ph = self._placeholder()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    f"""
                    INSERT INTO jobs (
                        job_id, packet_id, title, provider, model,
                        enable_prompt_caching, inject_ungrounded_probe,
                        documents_json, status, created_by, created_at
                    ) VALUES ({', '.join([ph] * 11)})
                    """,
                    (
                        job_id,
                        packet_id,
                        title,
                        provider,
                        model,
                        1 if enable_prompt_caching else 0,
                        1 if inject_ungrounded_probe else 0,
                        docs_json,
                        status,
                        created_by,
                        created_at,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return {
            "job_id": job_id,
            "packet_id": packet_id,
            "title": title,
            "provider": provider,
            "model": model,
            "enable_prompt_caching": enable_prompt_caching,
            "inject_ungrounded_probe": inject_ungrounded_probe,
            "documents": documents,
            "status": status,
            "created_by": created_by,
            "created_at": created_at,
        }

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        ph = self._placeholder()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    f"""
                    SELECT job_id, packet_id, title, provider, model,
                           enable_prompt_caching, inject_ungrounded_probe,
                           documents_json, status, created_by, created_at
                    FROM jobs WHERE job_id = {ph}
                    """,
                    (job_id,),
                )
                r = cur.fetchone()
            finally:
                conn.close()
        if not r:
            return None
        return {
            "job_id": r[0],
            "packet_id": r[1],
            "title": r[2],
            "provider": r[3],
            "model": r[4],
            "enable_prompt_caching": bool(r[5]),
            "inject_ungrounded_probe": bool(r[6]),
            "documents": [ParsedDocument(**d) for d in json.loads(r[7])],
            "status": r[8],
            "created_by": r[9],
            "created_at": r[10],
        }

    def list_jobs(self, limit: int = 25) -> List[Dict[str, Any]]:
        ph = self._placeholder()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    f"""
                    SELECT job_id, packet_id, title, provider, model,
                           enable_prompt_caching, status, created_by, created_at
                    FROM jobs ORDER BY created_at DESC LIMIT {ph}
                    """,
                    (limit,),
                )
                rows = cur.fetchall()
            finally:
                conn.close()
        return [
            {
                "job_id": r[0],
                "packet_id": r[1],
                "title": r[2],
                "provider": r[3],
                "model": r[4],
                "enable_prompt_caching": bool(r[5]),
                "status": r[6],
                "created_by": r[7],
                "created_at": r[8],
            }
            for r in rows
        ]

    def update_job_status(self, job_id: str, status: str) -> None:
        ph = self._placeholder()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(f"UPDATE jobs SET status = {ph} WHERE job_id = {ph}", (status, job_id))
                conn.commit()
            finally:
                conn.close()

    def save_checkpoint(
        self, job_id: str, step_name: str, payload: Dict[str, Any]
    ) -> JobCheckpointRecord:
        created_at = datetime.now(timezone.utc).isoformat()
        payload_json = json.dumps(payload)
        ph = self._placeholder()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                if self.is_postgres:
                    cur.execute(
                        f"""
                        INSERT INTO job_checkpoints (job_id, step_name, payload, created_at)
                        VALUES ({ph}, {ph}, {ph}::jsonb, {ph}::timestamp)
                        ON CONFLICT (job_id, step_name) DO UPDATE SET
                            payload = EXCLUDED.payload,
                            created_at = EXCLUDED.created_at
                        """,
                        (job_id, step_name, payload_json, created_at),
                    )
                else:
                    cur.execute(
                        f"""
                        INSERT OR REPLACE INTO job_checkpoints (job_id, step_name, payload, created_at)
                        VALUES ({ph}, {ph}, {ph}, {ph})
                        """,
                        (job_id, step_name, payload_json, created_at),
                    )
                conn.commit()
            finally:
                conn.close()
        return JobCheckpointRecord(
            job_id=job_id,
            step_name=step_name,  # type: ignore[arg-type]
            payload=payload,
            created_at=created_at,
        )

    def get_checkpoints(self, job_id: str) -> Dict[str, JobCheckpointRecord]:
        ph = self._placeholder()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    f"""
                    SELECT job_id, step_name, payload, created_at
                    FROM job_checkpoints
                    WHERE job_id = {ph}
                    ORDER BY created_at ASC
                    """,
                    (job_id,),
                )
                rows = cur.fetchall()
            finally:
                conn.close()
        out: Dict[str, JobCheckpointRecord] = {}
        for r in rows:
            raw_payload = r[2]
            payload = raw_payload if isinstance(raw_payload, dict) else json.loads(raw_payload)
            ts = r[3].isoformat() if hasattr(r[3], "isoformat") else str(r[3])
            rec = JobCheckpointRecord(
                job_id=r[0],
                step_name=r[1],  # type: ignore[arg-type]
                payload=payload,
                created_at=ts,
            )
            out[r[1]] = rec
        return out

    # ------------------------------------------------------------------
    # Workflow Runs & Audit Events
    # ------------------------------------------------------------------
    def save_run(self, run: WorkflowRunResult) -> None:
        ph = self._placeholder()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    f"""
                    INSERT INTO workflow_runs (
                        run_id, packet_id, packet_title, provider, model,
                        prompt_caching_enabled, cache_hit, obligations_count,
                        contradictions_count, citation_accuracy_pct, rejected_claims,
                        cost_usd, latency_ms, created_by, created_at, result_json
                    ) VALUES ({', '.join([ph] * 16)})
                    """,
                    (
                        run.run_id,
                        run.packet_id,
                        run.packet_title,
                        run.provider,
                        run.model,
                        1 if run.prompt_caching_enabled else 0,
                        1 if run.cache_hit else 0,
                        len(run.obligations),
                        len(run.contradictions),
                        run.verification.citation_accuracy_pct,
                        run.verification.rejected_ungrounded_claims,
                        run.token_usage.estimated_cost_usd,
                        run.latency_ms,
                        run.created_by,
                        run.created_at,
                        run.model_dump_json(),
                    ),
                )
                cur.execute(
                    f"""
                    INSERT INTO audit_events (run_id, actor, event_type, detail_json, created_at)
                    VALUES ({ph}, {ph}, {ph}, {ph}, {ph})
                    """,
                    (
                        run.run_id,
                        run.created_by,
                        "workflow_completed",
                        json.dumps(
                            {
                                "provider": run.provider,
                                "model": run.model,
                                "packet_id": run.packet_id,
                                "contradictions": len(run.contradictions),
                                "rejected_ungrounded": run.verification.rejected_ungrounded_claims,
                            }
                        ),
                        run.created_at,
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    def list_runs(self, limit: int = 50) -> List[Dict[str, Any]]:
        ph = self._placeholder()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    f"""
                    SELECT run_id, packet_id, packet_title, provider, model,
                           prompt_caching_enabled, cache_hit, obligations_count,
                           contradictions_count, citation_accuracy_pct, rejected_claims,
                           cost_usd, latency_ms, created_by, created_at
                    FROM workflow_runs
                    ORDER BY created_at DESC
                    LIMIT {ph}
                    """,
                    (limit,),
                )
                rows = cur.fetchall()
            finally:
                conn.close()
        return [
            {
                "run_id": r[0],
                "packet_id": r[1],
                "packet_title": r[2],
                "provider": r[3],
                "model": r[4],
                "prompt_caching_enabled": bool(r[5]),
                "cache_hit": bool(r[6]),
                "obligations_count": int(r[7]),
                "contradictions_count": int(r[8]),
                "citation_accuracy_pct": float(r[9]),
                "rejected_claims": int(r[10]),
                "cost_usd": float(r[11]),
                "latency_ms": float(r[12]),
                "created_by": r[13],
                "created_at": r[14],
            }
            for r in rows
        ]

    def get_run(self, run_id: str) -> Optional[WorkflowRunResult]:
        ph = self._placeholder()
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    f"SELECT result_json FROM workflow_runs WHERE run_id = {ph}",
                    (run_id,),
                )
                r = cur.fetchone()
            finally:
                conn.close()
        if not r:
            return None
        return WorkflowRunResult.model_validate_json(r[0])


db_store = DatabaseStore()
