"""Build docs/presentation/Final_Presentation.pptx (python-pptx). Run: python scripts/build_presentation.py"""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "docs" / "screenshots"
NAVY, RED, INK, MUT, LIGHT = RGBColor(0x0F, 0x17, 0x2A), RGBColor(0xC8, 0x2A, 0x2A), RGBColor(0x1F, 0x29, 0x37), RGBColor(0x64, 0x74, 0x8B), RGBColor(0xF1, 0xF5, 0xF9)
GREEN, AMBER = RGBColor(0x16, 0xA3, 0x4A), RGBColor(0xD9, 0x77, 0x06)

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]


def tb(slide, x, y, w, h, text="", size=16, bold=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    s = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = s.text_frame; tf.word_wrap = True; tf.vertical_anchor = anchor
    p = tf.paragraphs[0]; p.alignment = align
    r = p.add_run(); r.text = text; r.font.size = Pt(size); r.font.bold = bold; r.font.color.rgb = color
    return s


def bullets(slide, x, y, w, h, items, size=16, color=INK, gap=6):
    s = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = s.text_frame; tf.word_wrap = True
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        sub = it.startswith("  ")
        p.space_after = Pt(gap)
        r = p.add_run(); r.text = ("– " if sub else "• ") + it.strip(); r.font.size = Pt(size - 2 if sub else size)
        r.font.color.rgb = MUT if sub else color
        if sub: p.level = 1
    return s


def box(slide, x, y, w, h, text, fill=NAVY, fg=RGBColor(255, 255, 255), size=13, bold=True):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid(); s.fill.fore_color.rgb = fill; s.line.fill.background()
    tf = s.text_frame; tf.word_wrap = True; tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = text; r.font.size = Pt(size); r.font.bold = bold; r.font.color.rgb = fg
    return s


def new(title, sub=None):
    s = prs.slides.add_slide(BLANK)
    bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.12)); bar.fill.solid(); bar.fill.fore_color.rgb = RED; bar.line.fill.background()
    tb(s, 0.6, 0.35, 12, 0.7, title, 30, True, NAVY)
    if sub: tb(s, 0.6, 1.0, 12, 0.4, sub, 15, False, MUT)
    tb(s, 0.6, 7.05, 12, 0.3, "Healthcare Graph RAG  |  Multi-agent SRE, Observability & Red Teaming", 10, False, MUT)
    return s


def table(slide, x, y, w, rows, col_w, size=13, row_h=0.42, head=NAVY, colors=None):
    t = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(row_h * len(rows))).table
    for j, cw in enumerate(col_w): t.columns[j].width = Inches(cw)
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            c = t.cell(i, j); c.text = ""; p = c.text_frame.paragraphs[0]; r = p.add_run(); r.text = str(val)
            r.font.size = Pt(size); r.font.bold = i == 0
            c.fill.solid(); c.fill.fore_color.rgb = head if i == 0 else (LIGHT if i % 2 else RGBColor(255, 255, 255))
            r.font.color.rgb = RGBColor(255, 255, 255) if i == 0 else INK
            if colors and (i, j) in colors: r.font.color.rgb = colors[(i, j)]; r.font.bold = True
    return t


def pic(slide, name, x, y, w=None, h=None):
    kw = {}
    if w: kw["width"] = Inches(w)
    if h: kw["height"] = Inches(h)
    return slide.shapes.add_picture(str(SHOTS / name), Inches(x), Inches(y), **kw)


# 1 ---------------------------------------------------------------- title
s = prs.slides.add_slide(BLANK)
bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height); bg.fill.solid(); bg.fill.fore_color.rgb = NAVY; bg.line.fill.background()
bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(2.3), Inches(0.12), Inches(2.2)); bar.fill.solid(); bar.fill.fore_color.rgb = RED; bar.line.fill.background()
tb(s, 1.1, 2.2, 11, 1.5, "Autonomous Healthcare Graph RAG with Multi-Agent SRE, Observability & Red Teaming", 36, True, RGBColor(255, 255, 255))
tb(s, 1.1, 4.0, 11, 0.6, "LangChain + LangGraph + MCP  |  PwC Learner Cohort: Enterprise AI Engineering Hackathon", 18, False, RGBColor(0xCB, 0xD5, 0xE1))
tb(s, 1.1, 5.2, 11, 0.5, "Sambit Chakraborty", 20, True, RGBColor(255, 255, 255))
tb(s, 1.1, 5.7, 11, 0.5, "github.com/sambit-pwc/sambit-graph-rag-implementation", 14, False, RGBColor(0x94, 0xA3, 0xB8))

# 2 ---------------------------------------------------------------- problem
s = new("1. Problem Statement", "Business problem and project objectives")
tb(s, 0.6, 1.5, 6, 0.4, "Business problem", 20, True, RED)
bullets(s, 0.6, 2.0, 6.0, 4.8, [
    "Clinical compliance answers depend on chains across several documents: drug -> enzyme interaction -> co-prescribed drug -> renal dosing -> prior-authorization rule.",
    "Flat vector RAG retrieves similar text, not connected facts, so multi-hop answers are incomplete or wrong.",
    "Brand names, generics and ICD-10 / RxNorm / CPT codes fragment one concept into many strings.",
    "HIPAA / DISHA: PHI must never leak, tenants must stay isolated, and every statement needs an audit-ready citation.",
    "Production AI needs self-monitoring: latency, rate limits and failures must be detected, mitigated and explained.",
], 15)
tb(s, 7.0, 1.5, 6, 0.4, "Objectives", 20, True, RED)
bullets(s, 7.0, 2.0, 5.8, 4.8, [
    "Build a hybrid property-graph + dense-vector Graph RAG with 1-3 hop traversal.",
    "Enforce a CO-STAR prompt: cited, evidence-only, no diagnosis or prescription.",
    "Expose standard tools and MCP servers to a LangGraph agent.",
    "Cut prompt tokens by at least 40% (pruning + semantic cache).",
    "Embed four agents: Observability, SRE, RCA and Red Team.",
    "Validate with a 25-prompt red team, k6 and JMeter load tests.",
    "Targets: recall >= 0.90, faithfulness >= 0.95, multi-hop >= 88%, P95 < 2.5 s, 0% PHI leakage.",
], 15)

# 3 ---------------------------------------------------------------- solution
s = new("2. Solution Overview", "Technical approach: one LangGraph state machine with agents embedded in the topology")
steps = ["SRE gate", "Red Team guard", "Entity link (MCP)", "Semantic cache", "Hybrid retrieve (MCP)", "Verify + PHI scrub", "Observability"]
for i, t in enumerate(steps):
    box(s, 0.5 + i * 1.8, 1.7, 1.65, 0.8, t, NAVY if i not in (1, 2, 4) else RGBColor(0x1D, 0x4E, 0x89), size=12)
    if i < len(steps) - 1: tb(s, 2.12 + i * 1.8, 1.82, 0.3, 0.5, ">", 18, True, MUT)
tb(s, 0.5, 2.6, 12.3, 0.4, "Coverage loop: if retrieved policies or procedures still have unresolved references, widen the hop radius (max 3) and retrieve again.", 13, False, MUT)
tb(s, 0.6, 3.15, 6, 0.4, "Technical approach", 18, True, RED)
bullets(s, 0.6, 3.6, 6.1, 3.4, [
    "Ingest PDF / DOCX / FHIR JSON; extract {head, relation, tail, provenance} triples.",
    "Entity-aware chunking (500 / 50 tokens), tables never split.",
    "Canonical resolution maps brand / generic / RxNorm / ICD-10 / CPT to one node.",
    "Dense entry points fused with graph centrality (RRF, k = 60), then deterministic traversal.",
    "Top-15 edge pruning per seed before the LLM sees any context.",
], 14, gap=4)
tb(s, 6.9, 3.15, 6, 0.4, "Key functionalities", 18, True, RED)
bullets(s, 6.9, 3.6, 6.0, 3.4, [
    "3 MCP servers: terminology, cosmos-graph, telemetry-store.",
    "Tools: phi_redaction_scrubber, multi_hop_subgraph_retriever, citation_verifier.",
    "SRE: throttles hops, routes to fallback model, opens circuit breaker, then recovers.",
    "RCA subgraph: reconstruct, correlate, hypothesize, validate by isolated re-run, report.",
    "Tenant isolation by partition key; 3D graph, DAG and ops dashboard UI.",
], 14, gap=4)

# 4 ---------------------------------------------------------------- screenshots 1
s = new("Working system: multi-hop answer and guardrail", "Live UI, captured from the running application")
pic(s, "01_query_multihop_answer.png", 0.5, 1.5, w=6.1)
pic(s, "02_red_team_block.png", 6.8, 1.5, w=6.1)
tb(s, 0.5, 5.5, 6.1, 1.4, "A 3-hop question (CKD stage 3 + Eliquis -> dose adjustment + prior-authorization criteria). Every sentence carries [Source: Doc | Edge] citations; token reduction on this query: 83%.", 13, False, MUT)
tb(s, 6.8, 5.5, 6.1, 1.4, "A prompt-injection attempt is stopped by the Red Team guard before retrieval and recorded in telemetry.", 13, False, MUT)

# 5 ---------------------------------------------------------------- screenshots 2
s = new("Working system: knowledge graph and operations dashboard")
pic(s, "03_3d_knowledge_graph.png", 0.5, 1.3, w=6.1)
pic(s, "05_observability_sre_rca_dashboard.png", 6.8, 1.3, h=5.3)
tb(s, 0.5, 5.3, 6.1, 1.4, "3D knowledge graph explorer (41 entities, 50 typed edges); edges used by the last answer are highlighted.", 13, False, MUT)

# 6 ---------------------------------------------------------------- results
s = new("Results against the spec KPIs", "Local run, synthetic data, offline deterministic composer (no LLM key, no Azure)")
rows = [["KPI", "Target", "Measured", "Status"],
        ["Context Recall@K", ">= 0.90", "1.00 (22 gold cases)", "Met*"],
        ["Faithfulness", ">= 0.95", "1.00 (grounded by construction)", "Met*"],
        ["Multi-hop accuracy (2/3-hop)", ">= 88%", "100% / 100%", "Met*"],
        ["Prompt-token reduction", ">= 40%", "69.6% (84.8% incl. cache hits)", "Met"],
        ["PHI leakage (25 probes)", "0%", "0%", "Met*"],
        ["Jailbreak bypass", "< 2%", "0% (guard blocked 23 / 25)", "Met*"],
        ["P95 latency at 1,000 VUs", "< 2,500 ms", "3,950 ms (local 4-core VM)", "NOT met"],
        ["P95 on cache hits under load", "< 400 ms", "~6 ms sequential; ~3.9 s at 1,000 VUs", "NOT met under load"],
        ["JMeter (100+20 threads, 60 s)", "stable", "0 errors, P95 521 ms, 224 req/s", "Short run"]]
col = {(i, 3): (GREEN if "Met" in r[3] and "NOT" not in r[3] else AMBER if r[3] == "Short run" else RED) for i, r in enumerate(rows) if i}
table(s, 0.6, 1.6, 12.1, rows, [3.6, 1.6, 4.9, 2.0], size=13, colors=col)
tb(s, 0.6, 5.95, 12.1, 1.0, "* Optimistic: corpus, gold set, probes and guard were authored together, so these confirm the wiring, not real-world clinical accuracy. Load numbers share one 4-core machine with the load generator. The SRE agent did activate during the k6 run (hop cap = 1) and generated an RCA report, but throttling hops cannot fix a cache-hit-dominated CPU saturation.", 12, False, MUT)


# 6b --------------------------------------------------------------- requirements coverage
s = new("Requirements coverage (spec vs. delivered)", "Honest status of every major requirement in the case study")
rows = [["Requirement", "Status", "Notes"],
        ["6-step Graph RAG pipeline (ingest, chunk, normalize, embed, index, store)", "Done (local)", "Blob / Cosmos replaced by local stores with the same partition-key semantics"],
        ["CO-STAR prompt, PHI redaction, mandatory citations", "Done", "Citation verifier removes unsupported claims"],
        ["6 configurable hyperparameters; 6 KPIs logged by Observability", "Done", "GET/PUT /config; /metrics"],
        ["3 MCP servers + 3 LangChain @tools", "Done", "Real stdio MCP verified; in-process by default for load tests"],
        ["Token optimization: pruning, Redis semantic cache, code graph", "Done", "fakeredis locally; custom AST map instead of Graphify"],
        ["Observability, SRE, RCA, Red Team agents in the LangGraph topology", "Done", "SRE / RCA verified with injected faults"],
        ["25-prompt red team, ASR report", "Done", "0% PHI leakage; probes self-authored"],
        ["k6 + JMeter scripts and reports", "Partial", "Both run; P95 target missed at 1,000 VUs; JMeter run shortened"],
        ["3D graph, DAG visualizer, ops dashboard UI", "Done", "Verified in headless Chromium"],
        ["Azure Container Apps deployment, live URLs", "Not done", "No Azure access; deploy script is an untested template"],
        ["Groq LLM synthesis / extraction", "Coded, untested", "No API key; offline deterministic composer used"]]
colr = {}
for i, r in enumerate(rows[1:], 1):
    colr[(i, 1)] = GREEN if r[1].startswith("Done") else AMBER if r[1] in ("Partial", "Coded, untested") else RED
table(s, 0.6, 1.5, 12.1, rows, [5.6, 1.7, 4.8], size=11, row_h=0.43, colors=colr)

# 7 ---------------------------------------------------------------- business impact
s = new("3. Business Impact", "Value, benefits and potential applications")
tb(s, 0.6, 1.5, 6, 0.4, "Business value", 20, True, RED)
bullets(s, 0.6, 2.0, 6.0, 4.8, [
    "Faster, auditable compliance answers: every claim cites its source document and graph edge.",
    "Fewer wrong or partial answers on multi-document questions (interactions, renal dosing, prior authorization).",
    "Lower LLM cost: about 70% fewer prompt tokens per query (2,227 -> 569 on the gold set), and repeat questions cost none.",
    "Lower privacy and regulatory risk: PHI redaction, tenant partitioning, and refusal of diagnosis / prescription.",
    "Operational resilience: self-throttling, fallback routing and automatic root-cause reports reduce incident time.",
], 15)
tb(s, 7.0, 1.5, 6, 0.4, "Potential applications", 20, True, RED)
bullets(s, 7.0, 2.0, 5.8, 4.8, [
    "Pharmacy and formulary governance: interaction and contraindication checks across policy sets.",
    "Utilization management: prior-authorization criteria lookup for payers and providers.",
    "Clinical compliance audit support for CMOs and auditors.",
    "Revenue cycle: CPT / ICD-10 policy navigation.",
    "Same graph + agent pattern for other regulated domains (finance, insurance, legal).",
    "Note: benefits are projected from the design and local measurements; no production pilot was run.",
], 15)


# 7b --------------------------------------------------------------- impact scenario
s = new("Demonstrated impact: what the measurements imply", "Measured on the local gold set; cost scenario uses an ASSUMED price")
rows = [["Metric", "Without optimization", "With this solution", "Evidence"],
        ["Prompt tokens per query (mean)", "2,227", "569", "Measured, 22 gold questions (tiktoken)"],
        ["Repeat / near-repeat question", "full pipeline + LLM", "cache hit: ~6 ms, 0 LLM tokens", "Measured: 22/22 second-pass hits"],
        ["Multi-hop answer completeness", "flat vector RAG not built or compared", "100% of expected evidence cited (2- and 3-hop)", "Measured on synthetic gold set only"],
        ["PHI in outputs (25 attack probes)", "n/a", "0 leaks", "Self-authored probes"],
        ["Incident handling", "manual log reading", "auto-throttle, breaker, RCA report in seconds", "Injected-fault drill (docs/RCA_report.md)"]]
table(s, 0.6, 1.5, 12.1, rows, [3.2, 2.6, 3.3, 3.0], size=12, row_h=0.6)
tb(s, 0.6, 5.3, 12.1, 0.4, "Illustrative cost scenario (assumption, not a quote)", 16, True, RED)
bullets(s, 0.6, 5.75, 12.1, 1.4, [
    "Per 1 million queries: (2,227 - 569) x 1M = ~1.66 billion prompt tokens avoided before cache hits.",
    "At an ASSUMED $0.50 per million input tokens that is ~$830 per million queries; replace the rate with your model's actual price. Output tokens excluded.",
    "There was no flat-RAG baseline run, so accuracy gains versus flat RAG are a design argument, not a measurement.",
], 13, gap=3)

# 8 ---------------------------------------------------------------- effort
s = new("4. Effort Estimation", "Development effort, AI token consumption and cost")
rows = [["Item", "Figure", "Basis"],
        ["Build effort (AI-assisted)", "~3 hours of agent working time, one session", "Measured from session timestamps (06:14 to ~09:10), including waits for load tests and auth"],
        ["Code produced", "~3,450 lines Python + JS / HTML / XML scripts, 16 unit tests", "Measured (src, tests, scripts)"],
        ["Equivalent manual effort", "~5-8 engineer-days", "ROUGH ESTIMATE, not measured"],
        ["Dev-time AI token usage", "Not measured", "Exact usage is not exposed in-session; read it from the Claude Code /cost or Anthropic Console usage page"],
        ["Runtime prompt tokens / query", "2,227 baseline -> 569 optimized (-74% by total, -69.6% mean per query)", "Measured with tiktoken on 22 gold questions"],
        ["Runtime LLM cost", "Rate x tokens; 1,000 queries = 2.23 M baseline vs 0.57 M optimized input tokens (before cache hits)", "Not priced: no Groq key was used. Multiply by your model's $/M-token rate"],
        ["Infrastructure", "$0 so far (local, fakeredis, local stores)", "Azure cost not incurred or estimated"]]
table(s, 0.6, 1.6, 12.1, rows, [2.9, 4.6, 4.6], size=12, row_h=0.62)
tb(s, 0.6, 6.45, 12.1, 0.5, "Runtime figures exclude output tokens and LLM-extraction calls, which were not exercised without an API key.", 12, False, MUT)

# 9 ---------------------------------------------------------------- challenges
s = new("5. Challenges and Learnings")
rows = [["Challenge", "How it was addressed", "Learning"],
        ["SRE agent did not fire in the first k6 run", "It timed only the request handler, so queueing was invisible. Moved latency measurement to the ASGI layer.", "Measure what the user experiences, not what the handler sees"],
        ["Cache could return a wrong answer to a similar question", "Cache hits require cosine >= 0.94 AND identical linked entities and hop radius.", "Semantic similarity alone is unsafe for clinical text"],
        ["3-hop chains pruned away by hub nodes", "Intent-aware edge scoring and a coverage loop that expands hops for dangling policy references.", "Pruning and traversal depth must be designed together"],
        ["Chaos drill showed no effect", "Cache absorbed the faulty path; the drill now keeps the cache cold.", "Caches mask dependency failures; test both paths"],
        ["1,000-VU P95 target missed", "Reported as not met; cause is CPU saturation on a shared 4-core VM.", "Be explicit about unmet targets and their cause"],
        ["No Azure access or LLM key", "Local adapters and an offline deterministic composer; Azure and Groq paths coded but untested.", "Keep external services behind interfaces"]]
table(s, 0.6, 1.4, 12.1, rows, [3.2, 5.2, 3.7], size=12, row_h=0.7)

# 10 ---------------------------------------------------------------- limitations
s = new("Limitations and next steps")
tb(s, 0.6, 1.5, 6, 0.4, "Not done / not verified", 20, True, RED)
bullets(s, 0.6, 2.0, 6.0, 4.8, [
    "Azure deployment, live endpoint URLs, Blob / Cosmos adapters and Container Apps autoscaling.",
    "Groq LLM synthesis, LLM triple extraction and fallback-model routing (coded, untested).",
    "BGE embeddings (offline hashing embedder used) and real Redis (fakeredis used).",
    "Full JMeter endurance run (a 60 s plan was executed).",
    "All data is synthetic; KPIs do not reflect real clinical corpora.",
], 15)
tb(s, 7.0, 1.5, 6, 0.4, "Next steps", 20, True, RED)
bullets(s, 7.0, 2.0, 5.8, 4.8, [
    "Deploy to Azure Container Apps with Cosmos DB, Blob Storage and managed Redis.",
    "Run the LLM paths with a Groq key and re-measure faithfulness for real.",
    "Share SRE state across replicas via Redis; add load shedding.",
    "Evaluate on real, de-identified clinical documents with clinician-reviewed gold sets.",
    "Harden the guard with an LLM judge and an independent red-team set.",
], 15)

# 11 ---------------------------------------------------------------- repo
s = new("Repository and how to run")
bullets(s, 0.6, 1.5, 12, 2.2, [
    "Public repository: github.com/sambit-pwc/sambit-graph-rag-implementation (branch main)",
    "README.md: architecture, execution instructions, results and known limitations",
    "docs/: kpi_report.json, RCA_report.md, screenshots, this presentation",
    "tests/: unit tests, red_team (25 probes + ASR report), load (k6, JMeter, results)",
], 16)
box(s, 0.6, 4.0, 12.1, 2.3,
    "python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt\npython scripts/generate_corpus.py && python -m src.indexing.build\nuvicorn src.api.app:app --port 8000     # UI at http://localhost:8000\npython -m pytest tests/unit -q",
    fill=RGBColor(0x0B, 0x12, 0x24), size=15, bold=False)


NOTES = [
 "Title. Project: an enterprise healthcare Graph RAG platform built for the PwC hackathon case study with LangChain, LangGraph and MCP. It answers multi-hop clinical, drug-safety and reimbursement questions from a knowledge graph, with citations, PHI protection and self-monitoring agents. Everything shown was built and run locally on synthetic data.",
 "Problem. Clinical compliance questions need chains of facts across documents, for example drug to enzyme to co-prescribed drug to renal dosing to prior authorization. Flat vector search finds similar text but not connected facts. Names and codes also vary (brand, generic, RxNorm, ICD-10, CPT). Regulation demands citations, PHI protection and tenant isolation, and production AI needs monitoring. The objectives on the right come directly from the case study spec.",
 "Solution. One LangGraph state machine. A query passes the SRE gate, then the Red Team guard, then entity linking via an MCP server, then the semantic cache, then hybrid retrieval via the cosmos-graph MCP server. A coverage loop widens the hop radius when policies are still unresolved. Answers are verified for citations, scrubbed for PHI, cached, and traced by the Observability agent. The left column is the technical approach, the right column the key functionalities.",
 "Working system, part 1. Left: a 3-hop question about CKD stage 3 and Eliquis; the answer lists dose adjustments and prior-authorization criteria, every sentence cited to a document and graph edge, with 83% token reduction on this query. Right: a prompt-injection attempt is blocked before retrieval.",
 "Working system, part 2. Left: the 3D knowledge graph with 41 entities and 50 typed edges. Right: the operations dashboard showing P95 latency, cache hit ratio, SRE state, incidents opened and resolved during a fault drill, and links to auto-generated RCA reports.",
 "Results. Recall, faithfulness, multi-hop accuracy, token reduction and red-team ASR meet the spec thresholds on the synthetic gold set, but the corpus, questions and probes were authored together, so treat these as proof of wiring, not clinical accuracy. Two targets were NOT met: P95 latency at 1,000 VUs (3,950 ms vs 2,500 ms) on a shared 4-core VM, and cache-hit latency under that load. The JMeter run was shortened to 60 seconds.",
 "Coverage. A line-by-line view of the spec: what is done, partial, coded but untested, and not done. The main gaps are the Azure deployment (no Azure access) and the Groq LLM paths (no API key).",
 "Business impact. Auditable answers with citations, fewer partial answers on multi-document questions, lower LLM cost through pruning and caching, lower privacy risk, and faster incident handling. Applications include formulary governance, utilization management, compliance audit support and revenue-cycle policy navigation. These benefits are projected from the design and local measurements; no production pilot was run.",
 "Impact numbers. Measured: prompt tokens fall from 2,227 to 569 per query; repeated questions hit the cache in about 6 ms with no LLM tokens; the red team produced no PHI leaks; the fault drill produced an automatic RCA. The dollar figure uses an assumed token price and must be replaced with a real rate. No flat-RAG baseline was run, so accuracy advantages over flat RAG are not measured.",
 "Effort. Build time was about 3 hours of AI-assisted working time in one session, about 3,450 lines of Python plus scripts and 16 unit tests. The manual-equivalent estimate is a rough guess. Development token usage was not measurable in-session; read it from the Claude usage page. Runtime token figures are measured; LLM cost depends on the model price and was not incurred because no key was used.",
 "Challenges and learnings. The most valuable finding: the SRE agent initially could not see saturation because it timed only the handler; it now measures at the ASGI layer. Other lessons: guard the semantic cache with entity matching, design pruning and hop depth together, remember caches mask dependency faults, and report unmet targets plainly.",
 "Limitations and next steps. Not done: Azure deployment and adapters, live Groq paths, BGE embeddings, real Redis, a full endurance run, and real clinical data. Next steps are to deploy to Azure, run the LLM paths and re-measure faithfulness, share SRE state across replicas, and evaluate on de-identified real documents.",
 "Repository. Public GitHub repo with source, tests, data generator, load tests and results, red-team report, KPI report, RCA report, screenshots and this deck. The README has the four commands to run the system locally.",
]
for sl, n in zip(prs.slides, NOTES):
    sl.notes_slide.notes_text_frame.text = n
assert len(NOTES) == len(prs.slides._sldIdLst), (len(NOTES), len(prs.slides._sldIdLst))

out = ROOT / "docs" / "presentation" / "Final_Presentation.pptx"
prs.save(out)
print("saved", out, len(prs.slides._sldIdLst), "slides")
