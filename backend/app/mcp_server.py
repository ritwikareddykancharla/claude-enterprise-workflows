"""Model Context Protocol (MCP) JSON-RPC 2.0 document-packet tool server.

Exposes 5 strictly-typed enterprise knowledge tools with JSON Schema validation
and exact character-offset citation grounding `(doc_id, span_start, span_end)`.
"""

from __future__ import annotations

import re
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from backend.app.models import (
    ContradictionItem,
    DocumentItem,
    DocumentPacket,
    ExtractedObligation,
    SpanCitation,
)

# Canonical enterprise policy/contract extraction patterns with normalized units
OBLIGATION_RULES: List[Dict[str, Any]] = [
    {
        "metric_key": "breach_notification_hours",
        "topic": "Security Incident & Breach Notification SLA",
        "owner": "Security Operations / Privacy Officer",
        "severity": "critical",
        "pattern": re.compile(
            r"(?:notify|report|escalat|notification)[^.\n]{0,160}?(?:within|later\s+than)\s+(\d+)\s*(hour|hours|hr|hrs)\b",
            re.IGNORECASE,
        ),
        "alt_pattern": re.compile(
            r"(?:later\s+than|within)\s+(\d+)\s*(hour|hours|hr|hrs)[^.\n]{0,160}?(?:breach|incident|leakage|disclosure)",
            re.IGNORECASE,
        ),
        "unit": "hours",
    },
    {
        "metric_key": "rto_minutes",
        "topic": "Recovery Time Objective (RTO)",
        "owner": "Site Reliability Engineering (SRE)",
        "severity": "critical",
        "pattern": re.compile(
            r"Recovery\s+Time\s+Objective\s*(?:\(RTO\))?\s*(?:of|:)?\s*(\d+)\s*(minute|minutes|min|hour|hours|hr|hrs)\b",
            re.IGNORECASE,
        ),
        "unit": "minutes",
    },
    {
        "metric_key": "data_retention_days",
        "topic": "Audit Log & Data Retention Lifecycle",
        "owner": "Compliance & Records Governance",
        "severity": "high",
        "pattern": re.compile(
            r"(?:retain(?:ed)?|purge(?:d)?|retention)[^.\n]{0,120}?(?:for|after)\s+(\d+)\s*(day|days|year|years)\b",
            re.IGNORECASE,
        ),
        "unit": "days",
    },
    {
        "metric_key": "key_rotation_days",
        "topic": "Cryptographic Key Rotation Cadence",
        "owner": "Cloud Security / KMS Engineering",
        "severity": "high",
        "pattern": re.compile(
            r"(?:key|keys)[^.\n]{0,120}?rotat(?:ed|ion|es)[^.\n]{0,60}?every\s+(\d+)\s*(day|days|month|months|year|years)\b",
            re.IGNORECASE,
        ),
        "unit": "days",
    },
    {
        "metric_key": "api_burst_rpm",
        "topic": "Enterprise API Burst Rate Quota",
        "owner": "Platform API Gateway Team",
        "severity": "medium",
        "pattern": re.compile(
            r"API\s+burst\s+quota\s+of\s+(\d+)\s*(requests\s+per\s+minute|rpm)\b",
            re.IGNORECASE,
        ),
        "unit": "rpm",
    },
    {
        "metric_key": "subprocessor_notice_days",
        "topic": "Sub-processor Advance Written Notice",
        "owner": "Vendor Risk & Legal",
        "severity": "medium",
        "pattern": re.compile(
            r"provide\s+(\d+)\s*(day|days)\s+advance\s+written\s+notice\b",
            re.IGNORECASE,
        ),
        "unit": "days",
    },
]


MCP_TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "mcp_list_packet_documents",
        "description": "List all documents in a multi-document enterprise packet with metadata, page counts, and character lengths.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "packet_id": {"type": "string", "description": "Unique enterprise packet identifier"},
            },
            "required": ["packet_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mcp_search_packet_clauses",
        "description": "Search across all documents in a packet for normative clauses matching a topic or keyword query, returning exact character spans.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "packet_id": {"type": "string"},
                "query_terms": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                },
            },
            "required": ["packet_id", "query_terms"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mcp_extract_obligations",
        "description": "Extract structured contractual/operational obligations with exact (doc_id, span_start, span_end) citations.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "packet_id": {"type": "string"},
                "doc_ids": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["packet_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mcp_detect_contradictions",
        "description": "Cross-reference extracted obligations across packet documents to identify numeric/SLA contradictions with dual-span provenance.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "packet_id": {"type": "string"},
                "obligations": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["packet_id", "obligations"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mcp_verify_span_citation",
        "description": "Strictly verify that a claimed citation (doc_id, span_start, span_end, quote) exists verbatim in the source document.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "packet_id": {"type": "string"},
                "doc_id": {"type": "string"},
                "span_start": {"type": "integer", "minimum": 0},
                "span_end": {"type": "integer", "minimum": 1},
                "quote": {"type": "string", "minLength": 1},
            },
            "required": ["packet_id", "doc_id", "span_start", "span_end", "quote"],
            "additionalProperties": False,
        },
    },
]


def _normalize_to_base_unit(value: int, raw_unit: str, target_unit: str) -> Tuple[float, str]:
    u = raw_unit.lower().strip()
    if target_unit == "hours":
        return float(value), f"{value} hours"
    if target_unit == "minutes":
        if u.startswith("hour") or u.startswith("hr"):
            return float(value * 60), f"{value} hours ({value * 60} min)"
        return float(value), f"{value} minutes"
    if target_unit == "days":
        if u.startswith("year"):
            return float(value * 365), f"{value} years ({value * 365} days)"
        if u.startswith("month"):
            return float(value * 30), f"{value} months ({value * 30} days)"
        return float(value), f"{value} days"
    if target_unit == "rpm":
        return float(value), f"{value} rpm"
    return float(value), f"{value} {raw_unit}"


def validate_tool_arguments(tool_name: str, arguments: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """Strict JSON Schema validation for MCP tool invocations."""
    schema_def = next((t for t in MCP_TOOL_DEFINITIONS if t["name"] == tool_name), None)
    if not schema_def:
        return False, f"Unknown MCP tool: {tool_name}"
    schema = schema_def["inputSchema"]
    if not isinstance(arguments, dict):
        return False, "Tool arguments must be a JSON object"
    required = schema.get("required", [])
    props = schema.get("properties", {})
    for req in required:
        if req not in arguments or arguments[req] is None:
            return False, f"Missing required property: {req}"
    if schema.get("additionalProperties") is False:
        extra = set(arguments.keys()) - set(props.keys())
        if extra:
            return False, f"Unexpected properties: {sorted(extra)}"
    for key, val in arguments.items():
        if key not in props:
            continue
        expected_type = props[key].get("type")
        if expected_type == "string" and not isinstance(val, str):
            return False, f"Property '{key}' must be string"
        if expected_type == "integer" and (not isinstance(val, int) or isinstance(val, bool)):
            return False, f"Property '{key}' must be integer"
        if expected_type == "array" and not isinstance(val, list):
            return False, f"Property '{key}' must be array"
        if expected_type == "integer" and "minimum" in props[key] and val < props[key]["minimum"]:
            return False, f"Property '{key}' below minimum {props[key]['minimum']}"
        if expected_type == "string" and "minLength" in props[key] and len(val) < props[key]["minLength"]:
            return False, f"Property '{key}' shorter than minLength"
        if expected_type == "array" and "minItems" in props[key] and len(val) < props[key]["minItems"]:
            return False, f"Property '{key}' requires at least {props[key]['minItems']} items"
    return True, None


class MCPDocumentServer:
    """In-process + JSON-RPC 2.0 MCP server operating over DocumentPacket corpora."""

    def __init__(self, packets: Optional[Dict[str, DocumentPacket]] = None) -> None:
        self._packets: Dict[str, DocumentPacket] = packets or {}

    def register_packet(self, packet: DocumentPacket) -> None:
        self._packets[packet.packet_id] = packet

    def get_packet(self, packet_id: str) -> DocumentPacket:
        if packet_id not in self._packets:
            raise KeyError(f"Packet '{packet_id}' not registered in MCP server")
        return self._packets[packet_id]

    def list_tools(self) -> List[Dict[str, Any]]:
        return MCP_TOOL_DEFINITIONS

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        t0 = time.perf_counter()
        valid, err = validate_tool_arguments(tool_name, arguments)
        if not valid:
            return {
                "ok": False,
                "schema_valid": False,
                "error": err,
                "duration_ms": round((time.perf_counter() - t0) * 1000, 3),
            }
        try:
            if tool_name == "mcp_list_packet_documents":
                result = self._list_packet_documents(arguments["packet_id"])
            elif tool_name == "mcp_search_packet_clauses":
                result = self._search_packet_clauses(arguments["packet_id"], arguments["query_terms"])
            elif tool_name == "mcp_extract_obligations":
                result = self._extract_obligations(arguments["packet_id"], arguments.get("doc_ids"))
            elif tool_name == "mcp_detect_contradictions":
                result = self._detect_contradictions(arguments["packet_id"], arguments["obligations"])
            elif tool_name == "mcp_verify_span_citation":
                result = self._verify_span_citation(
                    arguments["packet_id"],
                    arguments["doc_id"],
                    arguments["span_start"],
                    arguments["span_end"],
                    arguments["quote"],
                )
            else:
                return {"ok": False, "schema_valid": False, "error": f"Unknown tool: {tool_name}"}
            return {
                "ok": True,
                "schema_valid": True,
                "result": result,
                "duration_ms": round((time.perf_counter() - t0) * 1000, 3),
            }
        except Exception as exc:
            return {
                "ok": False,
                "schema_valid": True,
                "error": str(exc),
                "duration_ms": round((time.perf_counter() - t0) * 1000, 3),
            }

    def handle_jsonrpc(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        req_id = payload.get("id", str(uuid.uuid4()))
        method = payload.get("method", "")
        params = payload.get("params") or {}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self.list_tools()}}
        if method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}
            outcome = self.call_tool(name, args)
            if not outcome.get("ok"):
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": outcome.get("error", "Tool execution error")},
                }
            return {"jsonrpc": "2.0", "id": req_id, "result": outcome["result"]}
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def _list_packet_documents(self, packet_id: str) -> Dict[str, Any]:
        pkt = self.get_packet(packet_id)
        return {
            "packet_id": pkt.packet_id,
            "title": pkt.title,
            "total_pages": pkt.total_pages,
            "documents": [
                {
                    "doc_id": d.doc_id,
                    "title": d.title,
                    "doc_type": d.doc_type,
                    "version": d.version,
                    "page_count": d.page_count,
                    "char_length": len(d.content),
                }
                for d in pkt.documents
            ],
        }

    def _search_packet_clauses(self, packet_id: str, query_terms: List[str]) -> Dict[str, Any]:
        pkt = self.get_packet(packet_id)
        hits: List[Dict[str, Any]] = []
        terms = [t.lower().strip() for t in query_terms if t.strip()]
        for doc in pkt.documents:
            # Split into sentence-like spans while tracking exact offsets
            for match in re.finditer(r"[^\n]+", doc.content):
                line = match.group(0)
                lower_line = line.lower()
                matched_terms = [t for t in terms if t in lower_line]
                if matched_terms:
                    hits.append(
                        {
                            "doc_id": doc.doc_id,
                            "doc_title": doc.title,
                            "span_start": match.start(),
                            "span_end": match.end(),
                            "matched_terms": matched_terms,
                            "excerpt": line,
                        }
                    )
        return {"packet_id": packet_id, "hit_count": len(hits), "hits": hits}

    def _extract_obligations(
        self, packet_id: str, doc_ids: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        pkt = self.get_packet(packet_id)
        docs = [d for d in pkt.documents if not doc_ids or d.doc_id in doc_ids]
        extracted: List[Dict[str, Any]] = []
        counter = 1
        for doc in docs:
            seen_spans: set[Tuple[str, int, int]] = set()
            for sent_match in re.finditer(r"[^\n]+", doc.content):
                sent_text = sent_match.group(0)
                sent_offset = sent_match.start()
                for rule in OBLIGATION_RULES:
                    patterns = [rule["pattern"]]
                    if "alt_pattern" in rule:
                        patterns.append(rule["alt_pattern"])
                    for pat in patterns:
                        m = pat.search(sent_text)
                        if not m:
                            continue
                        span_start = sent_offset
                        span_end = sent_offset + len(sent_text)
                        raw_quote = doc.content[span_start:span_end]
                        leading = len(raw_quote) - len(raw_quote.lstrip())
                        trailing = len(raw_quote) - len(raw_quote.rstrip())
                        span_start += leading
                        span_end -= trailing
                        quote = doc.content[span_start:span_end]
                        sig = (rule["metric_key"], span_start, span_end)
                        if sig in seen_spans or span_end <= span_start:
                            continue
                        seen_spans.add(sig)
                        num = int(m.group(1))
                        raw_unit = m.group(2)
                        norm_val, display_val = _normalize_to_base_unit(num, raw_unit, rule["unit"])
                        ob = ExtractedObligation(
                            obligation_id=f"OBL-{counter:03d}",
                            topic=rule["topic"],
                            owner=rule["owner"],
                            requirement=quote,
                            metric_key=rule["metric_key"],
                            metric_value=display_val,
                            severity=rule["severity"],
                            citation=SpanCitation(
                                doc_id=doc.doc_id,
                                doc_title=doc.title,
                                span_start=span_start,
                                span_end=span_end,
                                quote=quote,
                            ),
                            verified=False,
                        )
                        item = ob.model_dump()
                        item["_normalized_value"] = norm_val
                        item["_doc_type"] = doc.doc_type
                        extracted.append(item)
                        counter += 1
        return {
            "packet_id": packet_id,
            "obligation_count": len(extracted),
            "obligations": extracted,
        }

    @staticmethod
    def _parse_numeric_fallback(display_val: str) -> Optional[float]:
        # Extract normalized parenthetical value like "(240 min)" or leading number
        paren = re.search(r"\((\d+(?:\.\d+)?)\s*(?:min|days)\)", display_val)
        if paren:
            return float(paren.group(1))
        lead = re.search(r"(\d+(?:\.\d+)?)", display_val)
        return float(lead.group(1)) if lead else None

    def _detect_contradictions(
        self, packet_id: str, obligations: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        by_metric: Dict[str, List[Dict[str, Any]]] = {}
        for ob in obligations:
            by_metric.setdefault(ob["metric_key"], []).append(ob)

        contradictions: List[Dict[str, Any]] = []
        cid = 1
        for metric_key, items in by_metric.items():
            # Compare obligations across distinct documents
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    a, b = items[i], items[j]
                    if a["citation"]["doc_id"] == b["citation"]["doc_id"]:
                        continue
                    val_a = a.get("_normalized_value")
                    val_b = b.get("_normalized_value")
                    if val_a is None:
                        val_a = self._parse_numeric_fallback(str(a.get("metric_value", "")))
                    if val_b is None:
                        val_b = self._parse_numeric_fallback(str(b.get("metric_value", "")))
                    if val_a is None or val_b is None:
                        if a["metric_value"] == b["metric_value"]:
                            continue
                    elif abs(float(val_a) - float(val_b)) < 1e-6:
                        continue

                    # Build actionable resolution guidance
                    if metric_key == "breach_notification_hours" and val_a is not None and val_b is not None:
                        rec = (
                            f"Adopt the stricter notification SLA ({min(val_a, val_b):.0f} hours) across "
                            f"MSA, DPA, and SOP runbooks and issue a binding addendum."
                        )
                    elif metric_key == "rto_minutes" and val_a is not None and val_b is not None:
                        rec = (
                            f"Align DR runbook architecture and contractual SLA to a unified RTO target "
                            f"({min(val_a, val_b):.0f} min active-active or amend SLA to {max(val_a, val_b):.0f} min)."
                        )
                    elif metric_key == "data_retention_days" and val_a is not None and val_b is not None:
                        rec = (
                            f"Disable premature lifecycle purge policies and enforce the regulatory minimum "
                            f"retention window ({max(val_a, val_b):.0f} days) with WORM Object Lock."
                        )
                    elif metric_key == "key_rotation_days" and val_a is not None and val_b is not None:
                        rec = (
                            f"Standardize KMS automated key rotation to the stricter cadence "
                            f"({min(val_a, val_b):.0f} days) across all AWS accounts and HSM policies."
                        )
                    else:
                        rec = (
                            f"Reconcile conflicting {a['topic']} commitments ({a['metric_value']} vs {b['metric_value']}) "
                            f"before production sign-off."
                        )

                    conflict = ContradictionItem(
                        contradiction_id=f"CON-{cid:03d}",
                        topic=a["topic"],
                        metric_key=metric_key,
                        severity="critical" if a["severity"] == "critical" else "high",
                        summary=(
                            f"Conflicting {a['topic']}: {a['citation']['doc_title']} specifies "
                            f"{a['metric_value']} whereas {b['citation']['doc_title']} specifies {b['metric_value']}."
                        ),
                        value_a=a["metric_value"],
                        value_b=b["metric_value"],
                        citation_a=SpanCitation(**a["citation"]),
                        citation_b=SpanCitation(**b["citation"]),
                        resolution_recommendation=rec,
                        verified=False,
                    )
                    contradictions.append(conflict.model_dump())
                    cid += 1

        return {
            "packet_id": packet_id,
            "contradiction_count": len(contradictions),
            "contradictions": contradictions,
        }

    def _verify_span_citation(
        self,
        packet_id: str,
        doc_id: str,
        span_start: int,
        span_end: int,
        quote: str,
    ) -> Dict[str, Any]:
        pkt = self.get_packet(packet_id)
        doc: Optional[DocumentItem] = next((d for d in pkt.documents if d.doc_id == doc_id), None)
        if doc is None:
            return {
                "verified": False,
                "reason": f"Document ID '{doc_id}' does not exist in packet '{packet_id}'",
            }
        if span_start < 0 or span_end > len(doc.content) or span_start >= span_end:
            return {
                "verified": False,
                "reason": f"Span [{span_start}, {span_end}) out of bounds for doc length {len(doc.content)}",
            }
        exact_slice = doc.content[span_start:span_end]
        norm_slice = " ".join(exact_slice.split())
        norm_quote = " ".join(quote.split())
        if norm_slice != norm_quote:
            return {
                "verified": False,
                "reason": "Quoted text does not match exact source span slice",
                "expected_excerpt": exact_slice[:160],
            }
        return {
            "verified": True,
            "doc_id": doc_id,
            "span_start": span_start,
            "span_end": span_end,
            "matched_chars": len(exact_slice),
        }
