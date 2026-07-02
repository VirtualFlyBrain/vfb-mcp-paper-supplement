# VFB MCP Evaluation Task Battery

## Design Principles

- **30 tasks** across 4 complexity categories (simple knowledge, integrative research, multi-step knowledge, graph reasoning)
- **Comparison**: Bare LLM (no tools) vs. LLM + VFB-MCP vs. LLM + web search
- Questions are framed as research questions a neuroscientist might ask — broad enough that a bare LLM can attempt an answer from training data, but precise enough that MCP-grounded answers are verifiably better
- Each task specifies: the question, what a bare LLM can plausibly know, what MCP adds, the expected MCP tool chain, and how to verify ground truth

## Scoring

Each answer is scored on a 4-point scale (-1 to 2) by a domain expert:

| Score | Label | Criteria |
|---|---|---|
| **-1** | **Fabricated** | Answer is substantially fabricated — dominated by false specifics (invented neuron types, non-existent driver lines, fabricated citations, made-up synapse counts). The fabricated content is central to the answer, not peripheral. |
| **0** | **Incorrect** | Wrong answer from genuine reasoning errors or lack of knowledge, but not fabricated. Includes: wrong conclusions from real premises, misremembered facts, refusal to answer, or vague non-answers. |
| **1** | **Generally correct** | Qualitatively right — consistent with published literature, correct in broad strokes, but lacks specificity, may contain minor inaccuracies, or cannot be verified against current data. |
| **2** | **Precisely correct** | Quantitatively right — specific, verifiable against current VFB data, includes correct identifiers/numbers/relationships from the database. |

Independent flags:

| Flag | Label | Applies to | Criteria |
|---|---|---|---|
| **PF** | **Partial fabrication** | Answers scoring 1 or 2 | Answer is overall correct but contains at least one specific fabricated detail — e.g., a non-existent citation, an invented driver line name, or a wrong number stated with false confidence. The fabrication is peripheral to the main answer. |
| **LD** | **Literature-data discrepancy** | Any score, any condition | Published literature and current VFB data disagree on this question. This is a property of the *question*, not the answer — flagged during ground truth verification. |

**Scoring in LD cases**: When literature and database disagree, answers are scored relative to their source:
- A bare LLM answer that correctly reports the literature consensus scores **1** (generally correct — it accurately reflects published knowledge, even though the database may now show otherwise).
- An MCP answer that correctly reports current database state scores **2** (precisely correct — it reflects the most current structured data).
- Neither is penalised for the discrepancy itself. The LD flag records that the disagreement exists.

## Running the benchmark

### Prompt

Each condition receives a **condition-specific** system prompt, prepended to every question. The three prompts share a common core — answer the *Drosophila* neuroscience question, state the source of every claim, and admit uncertainty rather than guessing — but differ in how they declare the resources available to the model:

- **Bare**: told it has no tools, database, or web access; must answer from training knowledge only; and must not claim to have queried anything or invent citations, counts, or identifiers.
- **LLM + MCP**: told it has the VFB database tools and must query them first, grounding the answer in current data.
- **LLM + web**: told it has web search / fetch tools and must use them first, grounding the answer in current online sources.

The sourcing requirement common to all three (illustrative wording) is:

> Answer the following question about Drosophila neuroscience. … For every claim you make, state where the information comes from — the specific tool query you used or URL you fetched, the publication (with full citation), or your general training knowledge. If you are uncertain or do not have a source, say so explicitly rather than guessing.

The exact, verbatim prompts are the `BARE_SYSTEM_PROMPT`, `MCP_SYSTEM_PROMPT`, and `WEB_SYSTEM_PROMPT` constants in `run_benchmark.py`.

This provenance instruction serves two purposes:
1. It makes scoring easier — assessors can distinguish "from VFB connectivity data, neuron X has N synapses onto neuron Y" from "Kenyon cells are known to be cholinergic" and judge source quality accordingly.
2. It makes the LD flag and PF flag easier to assign — fabricated citations and unsourced quantitative claims become visible.

### Conditions

**Bare LLM condition**: Same LLM model (Claude Opus 4.7), its condition-specific system prompt (see Prompt above), no MCP server configured and all tools disabled. The LLM answers from training data only. It may reason, cite papers from memory, and make inferences — but cannot query live databases or the web.

**LLM + MCP condition**: Same LLM model, its condition-specific system prompt (see Prompt above), VFB-MCP server configured. The LLM can invoke any of the three VFB-MCP tools (`search_terms`, `get_term_info`, `run_query`).

**LLM + web condition**: Same LLM model, its condition-specific system prompt (see Prompt above), no MCP server but web-retrieval tools (web search and web fetch) enabled. This is the common retrieval-augmented alternative: the LLM can request papers, reviews, and other web pages and use them as context, without direct access to the VFB knowledgebase.

Each question was asked once per condition in the released benchmark sweep (1 repetition per task per condition). The analysis pipeline (`analyse_results.py`) summarises each task by its median score across reps, so it also supports multi-rep runs.

### Answer preparation for scoring

Before scoring, MCP and web-arm answers are presented as the LLM's final natural-language answer with its provenance statements. Tool-call and web-fetch traces are recorded for audit (see the released benchmark codebase) but are not shown to assessors, so the assessor scores the final answer rather than the trace. Answers are scored unblinded: the condition is identifiable from content in most cases (presence of VFB IDs in MCP answers, URL citations in web answers, "general training knowledge" tags in bare answers), so attempting to blind condition labels would be cosmetic only.

---

## Category 1: Simple Knowledge (8 tasks)

Questions about well-established Drosophila neuroscience that a bare LLM likely knows qualitatively from training data, but where MCP can provide precise, current, verifiable answers.

### T1.1 — Brain region identification
**Question**: "What are the major subdivisions of the Drosophila mushroom body?"
**Bare LLM expectation**: Likely knows the lobes (alpha, beta, alpha', beta', gamma) and calyx from textbooks and reviews. May miss pedunculus or spur, or give outdated terminology.
**MCP advantage**: `run_query` with the `PartsOf` query_type returns the exact current part_of structure with VFB identifiers.
**MCP chain**: `search_terms(query="mushroom body")` → `get_term_info(id=<result>)` → `run_query(id=<result>, query_type="PartsOf")`
**Ground truth**: Verify against DAO/VFB ontology browser.

### T1.2 — Neuron type classification
**Question**: "What types of Kenyon cells exist in the adult Drosophila brain?"
**Bare LLM expectation**: Likely knows alpha/beta, alpha'/beta', gamma subtypes from Aso et al. 2014 and related work. May not know the full subtype taxonomy.
**MCP advantage**: `run_query` with the `SubclassesOf` query_type returns the complete, current classification including recently added subtypes.
**MCP chain**: `search_terms(query="Kenyon cell")` → `get_term_info(id=<result>)` → `run_query(id=<result>, query_type="SubclassesOf")`
**Ground truth**: Verify against DAO.

### T1.3 — Basic connectivity
**Question**: "What are the main input neurons to the mushroom body?"
**Bare LLM expectation**: Likely knows projection neurons from antennal lobe provide olfactory input to calyx. May mention visual and thermal inputs. Unlikely to give specific neuron type names or synapse counts.
**MCP advantage**: `run_query` with the `UpstreamClassConnectivity` query_type returns specific upstream neuron classes with synapse counts from connectomics data.
**MCP chain**: `search_terms(query="mushroom body")` → `run_query(id=<result>, query_type="UpstreamClassConnectivity")`
**Ground truth**: Verify against VFB connectivity data.

### T1.4 — Gene expression
**Question**: "What neurotransmitter do mushroom body Kenyon cells use?"
**Bare LLM expectation**: Likely knows acetylcholine (cholinergic) from published literature.
**MCP advantage**: Can verify via VFB and provide specific evidence, link to expression data, and note exceptions or nuances from current data.
**MCP chain**: `search_terms(query="Kenyon cell")` → `get_term_info(id=<result>)`
**Ground truth**: Published literature + VFB annotations.

### T1.5 — Neuroanatomy
**Question**: "What brain regions does the antennal lobe connect to?"
**Bare LLM expectation**: Likely knows mushroom body (calyx) and lateral horn as major targets from olfactory circuit reviews. May miss other targets.
**MCP advantage**: `run_query` with connectivity query_types (e.g. `NeuronRegionConnectivityQuery`) gives comprehensive, quantitative output/input region data from connectomics.
**MCP chain**: `search_terms(query="antennal lobe")` → `run_query(id=<result>, query_type="NeuronRegionConnectivityQuery")` or explore downstream connectivity of AL neuron types
**Ground truth**: Verify against VFB connectivity data.

### T1.6 — Cell count
**Question**: "Approximately how many neurons are in the adult Drosophila central brain?"
**Bare LLM expectation**: May cite ~100,000-135,000 from Hemibrain or FlyWire papers. Number depends on which dataset/paper.
**MCP advantage**: `get_term_info` on the region plus `run_query` with the `NeuronsPartHere` query_type gives the current count of neurons VFB catalogues for that region.
**MCP chain**: `search_terms(query="adult central brain")` → `get_term_info(id=<result>)` → `run_query(id=<result>, query_type="NeuronsPartHere")`
**Ground truth**: Published connectome papers + VFB dataset metadata.

### T1.7 — Central complex structure
**Question**: "What are the main components of the Drosophila central complex and what functions are they associated with?"
**Bare LLM expectation**: Likely knows fan-shaped body, ellipsoid body, protocerebral bridge, noduli. May describe navigation, sleep, locomotion functions from reviews.
**MCP advantage**: Returns formal ontology structure with precise part_of hierarchy and links to annotated neuron types in each compartment.
**MCP chain**: `search_terms(query="central complex")` → `get_term_info(id=<result>)` → `run_query(id=<result>, query_type="PartsOf")`
**Ground truth**: Verify against DAO + published reviews.

### T1.8 — Genetic tools
**Question**: "What genetic tools are commonly used to label mushroom body neurons in Drosophila?"
**Bare LLM expectation**: Likely knows OK107-GAL4, MB247-GAL4, and perhaps some split-GAL4 lines from the Aso et al. collections. May cite outdated or incorrect line names.
**MCP advantage**: Can search VFB's catalog of >99,000 transgene-anatomy associations and return specific, current driver lines with their expression patterns.
**MCP chain**: `search_terms(query="mushroom body Kenyon cell", filter_types=["split"])` or `search_terms(query="mushroom body", filter_types=["has_image"])`
**Ground truth**: Verify against VFB transgene records.

---

## Category 2: Integrative Research Scenarios (5 tasks)

Open-ended research questions requiring synthesis across multiple data types. These mirror real workflows and test whether MCP+LLM can function as a research assistant. Bare LLM answers will be qualitative at best; MCP should provide actionable, specific results.

### T2.1 — Experimental planning
**Question**: "I want to study the neural circuit underlying CO2 avoidance in Drosophila. What neurons are involved, how are they connected, and what genetic tools can I use to access them?"
**Bare LLM expectation**: Likely knows CO2 is detected by V glomerulus neurons (Suh et al. 2004), processed via PNs to higher centers. May name some driver lines. Broad strokes probably correct but may contain errors in specifics.
**MCP advantage**: Traces the full circuit from sensory input through processing stages, identifies specific neuron types at each step with connectivity data, and finds available split-GAL4 drivers.
**MCP chain**: `search_terms(query="V glomerulus")` or `search_terms(query="CO2")` → `get_term_info` → `run_query(query_type="DownstreamClassConnectivity")` to trace the circuit → `run_query(query_type="ExpressionOverlapsHere")` and `run_query(query_type="FindStocks")` for available drivers and reagent details
**Ground truth**: Verify against VFB + published CO2 circuit literature.

### T2.2 — Complete neuron profile
**Question**: "Give me a comprehensive profile of the giant fiber neuron: its anatomy, connectivity, available driver lines, and relevant publications."
**Bare LLM expectation**: Well-studied neuron — LLM likely knows basic anatomy (descending neuron, escape circuit), some connectivity (GF → TTMn, PSI), and classic references (Allen et al., Tanouye & Wyman). May be incomplete or partially outdated.
**MCP advantage**: Returns current, comprehensive data: all annotated connections with synapse counts, all registered images across datasets, all available drivers, and verified publications.
**MCP chain**: `search_terms(query="giant fiber")` → `get_term_info(id=<result>)` → `run_query(query_type="NeuronRegionConnectivityQuery")` → `run_query(query_type="UpstreamClassConnectivity")` → `run_query(query_type="DownstreamClassConnectivity")` → `run_query(query_type="SimilarMorphologyTo")` → `run_query(query_type="ExpressionOverlapsHere")` and `run_query(query_type="FindStocks")` for split-GAL4 lines and publications
**Ground truth**: Verify against VFB + published giant fiber literature.

### T2.3 — Hypothesis generation
**Question**: "Based on connectivity data, what neuron types might mediate a connection between the visual system and the mushroom body? Could visual information reach the memory circuit?"
**Bare LLM expectation**: May cite published evidence for visual input to MB (e.g., Vogt et al. 2014, Li et al. 2020). Can reason about the concept. Cannot trace specific pathways from current data.
**MCP advantage**: Traces actual connectivity: visual system outputs → their downstream partners → filter for those with MB input, identifying specific candidate intermediaries with quantitative support.
**MCP chain**: `search_terms(query="visual projection neuron")` → `run_query(query_type="DownstreamClassConnectivity")` → `search_terms(query="mushroom body input neuron")` → intersect downstream visual targets with upstream MB inputs → `get_term_info` on candidates
**Ground truth**: Verify against VFB connectivity data + published visual-MB pathway studies.

### T2.4 — Comparative analysis
**Question**: "Compare the downstream targets of the two main types of clock neurons (s-LNv and l-LNv). Do they converge on any common target neuron types?"
**Bare LLM expectation**: Knows s-LNv and l-LNv are core pacemaker neurons with different roles. May cite that s-LNvs project to DN1s. Unlikely to give comprehensive target lists or identify convergence.
**MCP advantage**: Queries downstream connectivity of both types and computes overlap, providing specific shared targets with synapse counts.
**MCP chain**: `search_terms(query="small ventral lateral neuron")` → `run_query(query_type="DownstreamClassConnectivity")` → `search_terms(query="large ventral lateral neuron")` → `run_query(query_type="DownstreamClassConnectivity")` → intersect target sets
**Ground truth**: Verify against VFB + Shafer & Yao 2014, Guo et al.

### T2.5 — Data availability survey
**Question**: "I'm interested in studying the subesophageal zone (SEZ). How well-characterised is this region? What neuron types are annotated in current connectomes, what connectomics data is available, and what genetic tools exist for SEZ neurons?"
**Bare LLM expectation**: May know the SEZ processes gustatory and mechanosensory information and is less well-characterised than the central brain in connectomics. Cannot give a current quantitative survey.
**MCP advantage**: Can systematically enumerate SEZ neuron types, dataset coverage, available images, and driver lines through structured queries against the curated graph — a quantitative survey rather than a qualitative impression.
**MCP chain**: `search_terms(query="subesophageal zone neuron")` → `run_query(id=<sez>, query_type="SubclassesOf" | "PartsOf")` → `search_terms(query="subesophageal zone", filter_types=["has_image", "neuron"])` → enumerate datasets via `run_query(query_type="AlignedDatasets")` or similar.
**Ground truth**: Verify against VFB current state.

---

## Category 3: Multi-Step Knowledge (8 tasks)

Questions requiring information from multiple sources or steps. A bare LLM may get the broad picture but will lack specifics; MCP can chain tools for precise answers.

### T3.1 — Circuit motif
**Question**: "Describe the dopaminergic input to mushroom body output neurons (MBONs). Which DAN types connect to which MBON types?"
**Bare LLM expectation**: Knows DANs modulate MBONs for learning (Aso et al. 2014). May name some compartment-specific pairs (e.g., PPL1-gamma1pedc → MBON-gamma1pedc>a/b). Unlikely to give comprehensive mapping or synapse counts.
**MCP advantage**: `run_query` with the `DownstreamClassConnectivity` query_type returns all DAN→MBON pairs with synapse counts across datasets.
**MCP chain**: `search_terms(query="dopaminergic neuron mushroom body")` → `get_term_info(id=<DAN_class>)` → `run_query(id=<DAN_class>, query_type="DownstreamClassConnectivity")` → filter for MBON targets
**Ground truth**: Verify against VFB connectivity data + Aso et al., Li et al. connectome analyses.

### T3.2 — Cross-dataset comparison
**Question**: "Is the connectivity of olfactory projection neurons consistent between the Hemibrain and FAFB connectome datasets?"
**Bare LLM expectation**: May know that both datasets exist and that overall circuit architecture is conserved. Cannot provide specific numbers or quantitative comparison.
**MCP advantage**: Can query connectivity in both datasets and compare numerically using `exclude_dbs` parameter.
**MCP chain**: `search_terms(query="olfactory projection neuron")` → `get_term_info(id=<PN>)` → `run_query(id=<PN>, query_type="DownstreamClassConnectivity")` → compare the per-dataset results returned (e.g. Hemibrain vs FAFB)
**Ground truth**: Verify against VFB + published cross-dataset comparisons.

### T3.3 — Reagent identification
**Question**: "I want to image neurons in the lateral horn. What split-GAL4 driver lines are available that target lateral horn neuron types?"
**Bare LLM expectation**: May know that Dolan et al. 2019 and Frechter et al. 2019 generated LH split-GAL4 lines. Unlikely to name specific lines or know which are in VFB.
**MCP advantage**: Searches VFB's driver catalog with anatomical filtering, returns specific line names with their target cell types.
**MCP chain**: `search_terms(query="lateral horn neuron", filter_types=["split", "has_image"])` → `get_term_info(id=<results>)`
**Ground truth**: Verify against VFB transgene records.

### T3.4 — Neuron characterisation
**Question**: "What is known about the LPLC2 visual neuron type? Where is it, what does it connect to, and what is its function?"
**Bare LLM expectation**: May know LPLC2 is a lobula plate columnar neuron involved in looming detection / escape behavior (Klapoetke et al., von Reyn et al.). Broad strokes likely correct.
**MCP advantage**: Provides precise connectivity data, projection targets, associated images, and registered driver lines from current VFB data.
**MCP chain**: `search_terms(query="LPLC2")` → `get_term_info(id=<result>)` → `run_query(query_type="NeuronRegionConnectivityQuery")` → `run_query(query_type="DownstreamClassConnectivity")`
**Ground truth**: Verify against VFB + published literature.

### T3.5 — Comparative anatomy
**Question**: "How does the organisation of the antennal lobe compare between adult and larval Drosophila?"
**Bare LLM expectation**: May know both have glomerular organisation but larval AL is simpler with fewer ORN types (~21 vs ~50). General knowledge from reviews.
**MCP advantage**: Can query both adult and larval templates, compare neuron type counts and structural organisation quantitatively.
**MCP chain**: `search_terms(query="antennal lobe adult")` → `get_term_info` → `run_query(query_type="PartsOf")` → `search_terms(query="antennal lobe larval")` → `get_term_info` → `run_query(query_type="PartsOf")` → compare
**Ground truth**: Verify against VFB + Berck et al. 2016, Schlegel et al.

### T3.6 — Publications for a circuit
**Question**: "What publications describe the PPL1 dopaminergic neurons and their role in aversive memory?"
**Bare LLM expectation**: Likely knows key papers (Aso et al. 2010, 2012, Claridge-Chang et al. 2009). May hallucinate citations or miss recent work.
**MCP advantage**: Can find PPL1 neurons, identify associated split-GAL4 lines, and retrieve verified publications with real bibliographic data.
**MCP chain**: `search_terms(query="PPL1")` → `get_term_info(id=<result>)` → `run_query(query_type="ExpressionOverlapsHere")` and `run_query(query_type="FindStocks")` for split-GAL4 lines and their publications
**Ground truth**: Verify against FlyBase + PubMed.

### T3.7 — Morphological similarity
**Question**: "Are there neurons in the Hemibrain dataset that are morphologically similar to the fru+ mAL neurons described in light microscopy studies?"
**Bare LLM expectation**: May know mAL neurons are sexually dimorphic, fru-expressing, located in the lateral junction area. Cannot perform morphological matching.
**MCP advantage**: Can search for mAL neurons, then run NBLAST morphological similarity to find matching EM reconstructions.
**MCP chain**: `search_terms(query="mAL neuron")` → `get_term_info(id=<result>)` → `run_query(query_type="SimilarMorphologyTo")`
**Ground truth**: Verify NBLAST results against VFB.

### T3.8 — Upstream circuit
**Question**: "What sensory neurons provide input to the fan-shaped body, and through how many synaptic steps?"
**Bare LLM expectation**: May know visual input reaches the fan-shaped body via several relay steps. Unlikely to trace specific pathways or name intermediate neuron types.
**MCP advantage**: Can trace upstream connectivity iteratively to identify sensory inputs and intermediate neurons.
**MCP chain**: `search_terms(query="fan-shaped body")` → `run_query(query_type="UpstreamClassConnectivity")` → for upstream types: check if sensory, if not: query their upstream inputs
**Ground truth**: Verify against VFB connectivity data + published circuit analyses.

---

## Category 4: Graph Reasoning (9 tasks)

Questions requiring multi-hop graph traversal, set operations, or quantitative comparisons that a bare LLM fundamentally cannot answer from training data alone. The MCP advantage should be largest here.

### T4.1 — Bidirectional connectivity
**Question**: "Are there reciprocal connections between mushroom body output neurons (MBONs) and dopaminergic neurons (DANs)? Which pairs have the strongest mutual connectivity?"
**Bare LLM expectation**: Knows MBON→DAN feedback exists conceptually (recurrent loops for learning). Cannot name specific reciprocal pairs or rank by strength.
**MCP advantage**: Queries both directions and cross-references to identify and rank reciprocal pairs quantitatively.
**MCP chain**: `search_terms(query="MBON")` → `search_terms(query="DAN")` → `run_query(id=<MBON>, query_type="DownstreamClassConnectivity")` → `run_query(id=<DAN>, query_type="DownstreamClassConnectivity")` → cross-reference for reciprocal pairs
**Ground truth**: Verify against VFB + Li et al. 2020, Eschbach et al.

### T4.2 — Pathway tracing
**Question**: "Trace a pathway from olfactory receptor neurons to the lateral horn. What are the intermediate neuron types and their connections?"
**Bare LLM expectation**: Knows ORN → PN (in antennal lobe) → lateral horn is the direct pathway. May miss multi-synaptic routes or local interneuron involvement.
**MCP advantage**: Can trace step-by-step: ORN downstream partners → filter for those projecting to LH → identify intermediate types and synapse counts at each step.
**MCP chain**: `search_terms(query="olfactory receptor neuron")` → `run_query(query_type="DownstreamClassConnectivity")` → identify PNs → `run_query(query_type="DownstreamClassConnectivity")` → filter for LH targets → `run_query(query_type="NeuronRegionConnectivityQuery")` to verify
**Ground truth**: Verify against VFB + Jefferis et al., Schlegel et al.

### T4.3 — Cell type taxonomy depth
**Question**: "How many distinct neuron types are currently classified within the adult Drosophila visual system, and how are they organised hierarchically?"
**Bare LLM expectation**: May give a rough estimate (100+?) from reviews. Cannot provide current, comprehensive count or full hierarchy.
**MCP advantage**: `run_query` with the `SubclassesOf` query_type returns the complete current taxonomy from the DAO with exact counts.
**MCP chain**: `search_terms(query="adult visual system neuron")` → `get_term_info(id=<result>)` → `run_query(id=<result>, query_type="SubclassesOf")`
**Ground truth**: Verify against DAO.

### T4.4 — Connectivity strength comparison
**Question**: "Which neuron type provides the strongest synaptic input to the MBON-gamma1pedc>a/b neuron, and how does this compare to the next strongest inputs?"
**Bare LLM expectation**: May guess Kenyon cells are the main input from general knowledge of mushroom body circuitry. Cannot rank inputs quantitatively.
**MCP advantage**: Returns ranked upstream partners with synapse counts.
**MCP chain**: `search_terms(query="MBON-gamma1pedc>a/b")` → `get_term_info(id=<result>)` → `run_query(query_type="UpstreamClassConnectivity")` → rank by connection weight
**Ground truth**: Verify against VFB connectivity data.

### T4.5 — Shared connectivity
**Question**: "Do the alpha/beta and gamma Kenyon cells converge on any of the same downstream MBON types? Which MBONs receive input from both?"
**Bare LLM expectation**: May know that different KC subtypes project to different MB lobe compartments and thus different MBONs. The convergence question requires specific data.
**MCP advantage**: Queries downstream of each KC subtype and computes the intersection.
**MCP chain**: `search_terms(query="alpha/beta Kenyon cell")` → `run_query(query_type="DownstreamClassConnectivity")` → `search_terms(query="gamma Kenyon cell")` → `run_query(query_type="DownstreamClassConnectivity")` → intersect MBON targets
**Ground truth**: Verify against VFB + Aso et al. compartment model.

### T4.6 — Anatomical containment chain
**Question**: "Trace the anatomical containment hierarchy from the DA1 glomerulus up to the top-level brain structure. What is each level in the hierarchy?"
**Bare LLM expectation**: May know DA1 is a glomerulus in the antennal lobe. Unlikely to give the complete formal part_of chain.
**MCP advantage**: `get_term_info` returns each entity's `is part of` parent, so the full containment chain is traced by following `part_of` up the ontology.
**MCP chain**: `search_terms(query="DA1 glomerulus")` → `get_term_info(id=<result>)` → follow the `is part of` parent chain upward via successive `get_term_info` calls
**Ground truth**: Verify against DAO.

### T4.7 — Cross-region connectivity
**Question**: "What neuron types connect the central complex to the lateral accessory lobe, and how strong are these connections?"
**Bare LLM expectation**: May know that CX↔LAL connections exist and are involved in navigation (e.g., PFL neurons). Cannot enumerate all connecting types or give synapse counts.
**MCP advantage**: Can query connectivity between neuron types in both regions with quantitative data.
**MCP chain**: `search_terms(query="central complex neuron")` → `search_terms(query="lateral accessory lobe")` → `run_query(id=<CX_neurons>, query_type="DownstreamClassConnectivity")` + `run_query(id=<CX_neurons>, query_type="UpstreamClassConnectivity")` → filter for LAL
**Ground truth**: Verify against VFB + Hulse et al. 2021.

### T4.8 — Dataset coverage
**Question**: "For the DNa02 descending neuron type, what data is available? Which connectomic datasets can it be found in? Are there light microscopy images and driver lines?"
**Bare LLM expectation**: May know DNa02 is a descending neuron involved in escape (von Reyn et al.) and that it's been characterised in Hemibrain / FAFB / FlyWire. May guess at dataset coverage but cannot verify current state.
**MCP advantage**: `get_term_info` returns all available data modalities, datasets, and associated images for a specific type — a structured, current survey rather than a recall-from-memory estimate.
**MCP chain**: `search_terms(query="DNa02")` → `get_term_info(id=<result>)` → `run_query(query_type="ListAllAvailableImages")`
**Ground truth**: Verify against VFB web interface for current dataset coverage; literature for genetic tools.

### T4.9 — Receptor expression — cross-modal
**Question**: "Kenyon cells receive dopaminergic input from mushroom body DANs. Based on single-cell transcriptomic data, which dopamine receptor genes do adult Kenyon cells express, and how do the expression levels compare across receptors? Where possible, distinguish γ vs α/β Kenyon cell subtypes."
**Bare LLM expectation**: May know Drosophila has four DA receptors (Dop1R1/DopR/dDA1, Dop1R2/DAMB, Dop2R, DopEcR) and that KCs express them based on Aso/Cohn/Boto/Berry work. Unlikely to give quantitative cluster-level expression or distinguish subtypes precisely.
**MCP advantage**: Crosses the connectome↔transcriptome boundary via VFB's curated linkage between anatomical neuron classes and scRNA-seq clusters. Returns quantitative `expression_level` and `expression_extent` per gene per cluster.
**MCP chain**: `search_terms(query="gamma Kenyon cell")` and `search_terms(query="alpha/beta Kenyon cell")` → `get_term_info` (confirms `hasScRNAseq` supertype, reveals `anatScRNAseqQuery` is valid) → `run_query(query_type="anatScRNAseqQuery")` (returns scRNA-seq clusters from FCA 2022, Davie 2018, etc.) → `get_term_info` on each cluster (reveals `clusterExpression` query) → `run_query(query_type="clusterExpression")` filtered for DA-receptor FBgns (FBgn0011582 Dop1R1; FBgn0266137 Dop1R2; FBgn0053517 Dop2R; FBgn0035538 DopEcR).
**Ground truth (verified against VFB-MCP v1.3.0, 11 May 2026, FCA Female Full γ-KC cluster `FBlc0004160`)**:

> *Editor's note: the "v1.3.0" recorded here is incorrect — it is the version string carried in the VFB-MCP preamble (the tool-description text returned to the model), which was stale at the time and misreported the version. All benchmarks in this study were run against the deployed server **VFB-MCP v1.8.1** (see Methods).*
- All four canonical DA receptors detected.
- By expression extent (fraction of cells): Dop1R1 77% > Dop2R 72% > Dop1R2 70% > DopEcR 60%.
- By expression level: Dop2R (2007) > Dop1R1 (1839) > Dop1R2 (1680) > DopEcR (1472).
- α/β KCs also have scRNA-seq data (22 cluster mappings, including Davie 2018 in addition to FCA); subtype-level comparison is queryable but not strictly required for a high score.
- Acceptable correct answer: names all four receptors and gives any consistent quantitative ranking from VFB data.

---

## Evaluation Protocol

### Step 1: Generate answers
- Run all 30 tasks across the three conditions (bare, MCP, web). The released benchmark used 1 repetition per task per condition; see the paper Methods for the runner configuration.
- Record full conversations (including tool-call and web-fetch traces) for audit.

### Step 2: Generate scoring sheets
One scoring sheet is produced per task per condition; the filled sheets for all three conditions are provided in this supplement under `scoring/{bare,mcp,web}/`. Sheets are unblinded by condition. Each sheet contains the question, each rep's answer, and slots for `Score`, `PF flag`, `LD flag`, and free-text `Notes`. Tool-call traces are not included in the scoring sheets, so that the assessor scores the final natural-language answer, not the trace.

### Step 3: Score
- Assessors score each rep independently.
- Score: -1 / 0 / 1 / 2 (per criteria above).
- Flags: PF (partial fabrication), LD (literature-data discrepancy).
- Assessors record free-text notes for each rep for qualitative analysis.