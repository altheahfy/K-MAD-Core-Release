"""English edition of the operational guide with the default guide's topic IDs."""

CHANGE_IMPACT = (
    "\n\nIf the current submission exposes changeImpact, read "
    "changeImpact.requiredComparisonRefs and independently check what can be compared. "
    "Record the answer on the same evaluation_save independent-review for this exact subjectRef. "
    "Use no-impact with exact comparison references and reasons, no-comparison only with a justified "
    "scope and reason when there is no applicable basis, and unknown when a basis cannot be established. "
    "For impact, name each affected prior result, its saved grounds, and the reassessment of this "
    "exact subject. Confirm assessments for conditions by their due stages and retain the source of "
    "any reused Rule or observation. Core checks the references, version, role and required results. "
    "The independent reviewer decides whether the comparison and evidence are sufficient. "
    "An unanswered or unresolved assessment can be recorded and blocks new approval where required."
)

TOPICS = {
    "index": (
        "Core development guide",
        "Choose the section for your current work.",
        "Use this English index to start or resume work. Read the applicable child sections from this edition. Pass the returned contentDigest as expectedContentDigest with each subsequent section. If reading a page, keep the same section and use its nextOffset. On STALE, restart at en/index. This overview is not evidence of connection or authorization. For connection setup use kmad_read_connection_guide with en/index. For Japanese call this guide with section index.",
    ),
    "start": (
        "Start and verify the current target",
        "Confirm the project, role, purpose, and work.",
        "For a new project, prepare the project and Target folder in Core and work with Strategy on the initial Matrix. For an existing project, start with kmad_draft_list and confirm the selected Project and expected fields, then use kmad_work_read to find the pending assignment in the To Do List and its governing decision. Use the published input schema of the actual connection. For reads use list.expected. For writes copy work_read.workData.expected unchanged and supply contractVersion, operationId, and payload as required. Per-call configurations require the existing auth. Use schemaFor on kmad_draft_list when the client only shows a shortened definition, and collect all pages with the same contentDigest. Saving a work item or a proposal does not adopt it. A conversation acts on one Project and role. Read the current guide and Project yourself. Give the Operator the current meaningful step, how to reach its destination, and a short sign of success. Keep the full guide and later steps out of the chat. Ask only when a decision or a blocking unknown needs the Operator.",
    ),
    "start/purpose": (
        "Purpose and improvement cycle",
        "Choose an Outcome from observed capability gaps.",
        "Start with the user need and current Matrix. Use Matrix and Assessment to identify the smallest Outcome, specify its scope and deferred work, and agree the expected result with the Operator. Plan the actual structure and verification, implement the approved Design, review and decide on evidence, then feed evidence back to the Matrix. A positive planning, technical, or rule verdict may support a decision. The Operator makes each governing decision through Core. Historical results remain evidence for their own scope and versions.",
    ),
    "start/roles": (
        "Roles and authority",
        "Separate strategy, authoring, review, and Operator decisions.",
        "Strategy supports problem framing, Matrix, Assessment, Outcome, Feedback, and work routing. Author writes Plan, Design, Actual and Completion, and performs A-check and B-check. Independent R tests feasibility, conformity, and evidence through the appropriate reviews. The Operator uses the normal UI to adopt, FIX, approve or COMPLETE. The connection role is verified separately from independence. State your real contribution; role labels, re-enrollment and separate devices do not prove non-contribution. The authenticated result writer, condition assessor, and Operator decision are distinct.",
    ),
    "start/current-state": (
        "Current project and work",
        "Compare the live UI selection with authenticated reads.",
        "Verify the actual bridge or provider, role and project with kmad_connection_check and kmad_draft_list. Compare the UI project, outcome, exact subject, round and required work. No-project, stale, unknown and draft are separate states. Reopen the intended project through Core if needed, then obtain fresh expected. Fixed history can be read by exact reference across later selection changes within its eligibility; it cannot authorize an operation on a new target.",
    ),
    "matrix": (
        "Matrix and Outcome selection",
        "Distinguish Matrix definitions, assessments, and Outcome decisions.",
        "Use the adopted Matrix to describe capabilities and processes, the Assessment to record observed status by cell, and the Outcome to select the next scoped improvement. Drafting, review, and adoption have separate records. Keep the current Definition, active cell identities and meaning, and retained history distinct. Begin with the canonical Matrix reader and the current Assessment rather than historical names or guessed cell revisions.",
    ),
    "matrix/formation": (
        "Form a Matrix",
        "Form a scoped initial draft and prepare Operator adoption.",
        "State purpose, target, users, constraints, prohibitions, and current situation. Describe capabilities and processes with stable IDs, meaning and sources. For each coordinate explain whether it applies and the grounds; distinguish observations from hypotheses and gaps. Use the existing project Draft and save flow for initial formation. The Operator adopts it in Core. For after-adoption additions or changes use the Matrix revision flow rather than saving a replacement draft over the adopted result.",
    ),
    "matrix/revision": (
        "Revise an adopted Definition",
        "Review changes to meaning and lineage before adoption.",
        "Describe the change, active and replaced cell identities, meaning revisions, and impact on each related assessment and retained result. Submit under the Matrix revision contract. R compares exact old and new definitions, explicit mappings and conditions, and records independent judgment. Preserve records that no longer belong to the current population. The Operator decides adoption. Read back the relationship and actual retained or re-evaluated status rather than inferring from unchanged label text.",
    ),
    "matrix/assessment": (
        "Assess cells",
        "Record distinct observed, missing, and unconfirmed results.",
        "Use the adopted matrixRef and read the exact active cell identity and expectedRevision. Include each applicable cell once and record meaningful grounds for `achieved` or `gap` and the actual gap text where required. Do not infer unobserved results from other cells. Use an authorized batch when appropriate. Read back the collection and identify which observation and version support every changed claim.",
    ),
    "matrix/outcome": (
        "Propose an Outcome",
        "Agree on the intended result, route, scope, and deferred work.",
        "Strategy starts from a verified gap or establishes a direct basis under the canonical contract. Record the requested effect, how it is to be reached, what is in scope and deferred, and the rationale. Bind a matrix-origin Outcome to the exact Matrix, lead cell and qualifying supporting cell identities. Preserve existing evidence boundaries. Coordinate independent review and present the current proposal to the Operator for the decision.",
    ),
    "plan": (
        "Plan and FIX",
        "Discuss a concrete structure and freeze it as the review basis.",
        "Write Plan, acceptance criteria (AC), and Test Plan together. Have Strategy discuss the actual structure with the Operator and record the discussion on the exact proposal. Author binds the result to the current draft and performs A-check. Independent PLAN evaluation verifies the criteria, the five Rules, currentness, conditions and evidence. The Operator decides FIX on the exact eligible plan.",
    ),
    "plan/author": (
        "Author the Plan and perform A-check",
        "Describe the work, effects, error handling, and necessary tests.",
        "Explain the units, who owns and updates state, input, transformations and handoffs, storage and keys, triggers, order, success, retry, and cancellation. Compare alternatives that meet the same purpose, including user and AI operations. Put the agreed structure in Plan, observable results in AC, and representative positive, combined and negative tests in Test Plan. Save the documents together. With S's current agreement for the same proposal, use planAgreementRef and reflection to bind an unchanged draft, or include both when submitting its direct revision. Verify the resulting binding. Save A-check on the same subjectRef and planAgreementBindingRef. A-check grounds must say what was actually observed and what will be checked later.",
    ),
    "plan/structure": (
        "Describe the structure",
        "Connect the flow and retained state to acceptance and tests.",
        "Name the owner of each durable or temporary state. A reading-list example stores an ID, title and completion date as UTF-8 JSON through a single writer. A reader loads the committed result for display after save or restart. A failed save retains the previous committed data and the pending input; cancel discards only the pending changes. AC checks the result and Test Plan exercises restart and failure. If a small operation needs no persistence, state that directly. Define only conditions that actually need a named assessor, evidence, and deadline.",
    ),
    "plan/strategy-feedback": (
        "Discuss and record a structural agreement",
        "Agree on how the product works before evaluating the Plan.",
        "Strategy explains how the current proposal would work and where alternatives differ. Confirm which component owns important state, what is passed, storage and format, and what remains through restart, regeneration, failure or cancellation. For example, a display preference held outside the generated DOM survives a new view without copying state back out of the DOM. Resolve significant missing structure before recording agreement. Save evaluationKind strategy-feedback with planAgreement.action record on the exact proposal and give Author the complete agreement ref. Unresolved feedback may be REVIEW_REQUIRED without planAgreement. Bind and read back the author's reflection, then check the current proposal. A changed proposal requires a fresh assessment of reflection and agreement.",
    ),
    "plan/review": (
        "Independent PLAN evaluation and FIX",
        "Evaluate the fixed candidate, evidence, prior findings, and all five Rules.",
        "Read the candidate, Outcome, Plan/AC/Test Plan, strategy agreement and binding, A-check, conditions, and required prior evaluation. Check every Rule against its complete authoritative text, inspect relevant alternatives, and record your independent scope, non-contribution, evidence and limitations. Compare conditions, including the justifiable empty set, and save conditionDefinitionReview using the returned conditionsDigest. Use the current planAgreementBindingRef. A usable evaluation requires the exact current basis and conditions. Preserve prior findings with an exact priorDisposition when required. A usable PASS enables the Operator to consider FIX in Core.",
    ),
    "plan/source-scan": (
        "Source Scan",
        "Acquire scoped, versioned evidence within the authorized Target area.",
        "Author and Reviewer use kmad_plan_source_scan for a bounded inventory, file read, text search or syntax search. Use relative paths, an authorized scope and current write expected. Retain the material ref and page digest. Report the files and search actually used, exclusions, and limits. This states what was acquired, not what executed or what passed. If a write response is lost, look up the exact operationId through kmad_operation_read before doing anything else. An independent reviewer acquires their own evidence.",
    ),
    "design": (
        "Design and approval",
        "Detail the fixed structure and have it independently reviewed.",
        "Translate the fixed Plan into specific UI, API, schema, data flow, and failure behavior. Explain the effect and tradeoffs in the product's real paths. Submit the Design and request independent Design review using exact references. The Operator considers the specific Design for approval after the review.",
    ),
    "design/author": (
        "Submit the Design",
        "Bind concrete responsibilities, boundaries and tests to the fixed Plan.",
        "Read the Operator FIX decision named by basis.plan. From its subjectRef, read the fixed Plan, AC and Test Plan. Map the proposal's UI, data, APIs and roles to these fixed requirements. Describe storage, currentness, failure, retry, and cancellation as applicable. Use the existing conditions contract for any justified new conditions without weakening existing conditions. Submit design as the Design document. If a major meaning, scope or authority boundary must change, return to the appropriate upstream decision.",
    ),
    "design/review": (
        "Independent Design review",
        "Compare the specified implementation structure with the fixed Plan.",
        "Read the exact Design and follow basis.plan to the confirmed decision and fixed Plan/AC/Test Plan. Compare the proposed API, UI, schema, responsibilities, real entry points, state transitions and action count. Seek counterexamples outside the author packet, including failure paths and older inputs. Record technical judgment, each of the five Rules, evidence and limits, and dispositions for earlier findings. Read the exact submitted evaluation back. Compare actual and necessary conditions using the reported conditionsDigest, including an empty set where justified. The Operator makes the approval decision separately.",
    ),
    "design/repair": (
        "Repair a Design",
        "Return to the smallest appropriate step when meaning and implementation differ.",
        "Preserve the exact affected basis, evidence and findings. If a repair is within fixed scope, submit the Design correction and obtain a fresh independent review and any needed approval on the changed subject. A change to the Plan or Outcome requires the appropriate upstream decision. Do not rely on a previous PASS for a changed basis.",
    ),
    "implementation": (
        "Implementation and verification",
        "Implement the approved Design and submit tested Actual.",
        "Author works against the fixed Plan and approved Design. Run the applicable tests, record Actual and material observations, and submit on the same basis. R reviews the real code and results. The Operator makes the implementation approval on the exact reviewed subject.",
    ),
    "implementation/author": (
        "Implement, test and submit Actual",
        "Connect the code and results to the approved requirements.",
        "Read the approved Design, governing fixed Plan, and current work. Confirm the permitted target and compare the worktree. Follow the normal entry points and handle preserved data, retries and partial failures. Keep code and evidence changes within the authorized scope. For each AC and test give the change, observed outcome, exact sources, known limits and any unresolved finding. Distinguish synthetic, real user, untested, and failed cases. Submit the actual document under the current implementation applicability and basis.",
    ),
    "implementation/review": (
        "Independent Implementation review",
        "Check actual code, behavior, tests, conditions and earlier findings.",
        "Compare the real code and effect from entry to storage or UI with both approved bases. Seek unreported routes, missing or bypassed protections, and user friction. Verify the real scope of tests and Actual against your own observations; distinguish fixtures, supplied evidence, and tests you ran. R uses the normal independent-review route for technical and the five Rules, conditionDefinitionReview and required dispositions. On the exact reviewed subject, the Operator considers approval separately.",
    ),
    "implementation/operator-check": (
        "Operator use and decision",
        "Distinguish actual Operator checks from technical tests.",
        "Prepare only the justified representative Operator-use case. Explain the expected outcome and exact reviewed revision. The Operator reports actual use and decides in the ordinary UI. An author test, a synthetic decision in an isolated fixture, or an AI explanation cannot supply the Operator's result. Record unknown or pending checks honestly and preserve their evidence and role.",
    ),
    "completion": (
        "Completion and Feedback",
        "Move from accepted Actual to B-check, independent evaluation and Operator decision.",
        "After implementation approval, confirm the current basis and compare accepted Actual with every AC and relevant test. Record B-check and submit the Completion account. R independently checks final relevance and remaining assurance. The Operator makes COMPLETE and Strategy prepares the evidence-based Feedback after the relevant decision.",
    ),
    "completion/author": (
        "B-check and Completion submission",
        "Reconcile Actual, requirements and remaining changes.",
        "Read the accepted implementation and exact Design and Plan. Review AC, tests and earlier findings with current evidence, and distinguish resolved, justified hold, and unresolved. Confirm applicable deadlines, remaining confirmations, affected established capabilities and scope of regressions. Record B-check and Completion on the correct subject and retain the read-back of the result.",
    ),
    "completion/review": (
        "Independent COMPLETION review",
        "Check freshness, coverage, disposition and remaining impact.",
        "Use current approved Actual and B-check with the exact Completion candidate. Check the five authoritative Rules against changed coverage, evidence freshness, bindings and post-review changes. Confirm due conditions, reconsider earlier findings and bounded holds, and examine effects on previously achieved capabilities. Record your own observations and limitations. An eligible PASS supports the Operator's decision; positive historical results alone do not grant clearance.",
    ),
    "completion/feedback": (
        "Matrix Feedback",
        "Update Assessment only within the established scope of evidence.",
        "Read the accepted Completion and its exact scope. List observations, uncertainties, limitations and related active cells. Distinguish a completed Outcome from conclusions about other capabilities. Submit the evidence-backed feedback changes for the current Matrix and preserve all prior observation grounds and out-of-scope items. The Operator decides the change; read back the exact effect.",
    ),
    "collaboration": (
        "Coordinate through Core",
        "Assign real work and use exact versioned references.",
        "Use work_save for an accountable request, receipt, report or confirmation. Use message_send for a discussion that needs no work lifecycle. Share just enough exact references to identify target, prior decisions, current scope and authorization. Read changes back and distinguish saving a request, delivery, acceptance, completion, and Operator approval.",
    ),
    "collaboration/request": (
        "Create and hand off a request",
        "Identify who, what, why and on which basis.",
        "Create a Work item with content, optional assignee, scope, related refs and sourceKey as appropriate. Define only justified conditions, with applicability, due stage, assessor and evidence mode. Read it back. The signed-in assignee accepts the exact current work ref. Assignment guides routing; approval and permission are supplied by the corresponding authority and authenticated role, not the work text.",
    ),
    "collaboration/result": (
        "Report observations and results",
        "Use the same work and distinguish state from outcome.",
        "The assignee reports under the same Work after acceptance. Include exact refs, scope and limitations rather than copying credentials. A condition result must identify the exact condition and digest, actual status and evidence in its allowed mode. Matching current assessor and due stage matter. Read back work status as well as the saved answer. A work confirmation is separate from the product decision.",
    ),
    "collaboration/resume": (
        "Resume after a pause or a new conversation",
        "Recheck scope, role, and the saved work before continuing.",
        "Start with the intended Core instance and obtain a fresh list and authenticated identity. Read the exact current Work and canonical basis, identify which changes were accepted, and use existing valid participant credentials. Separate read-only historical references from current write targets. That same Work remains the coordination record. Do not replay a write merely because an earlier response was missed.",
    ),
    "recovery": (
        "Recover from a failure",
        "Distinguish stale state, unknown effect and invalid input.",
        "Read the actual error category and issue path. Refresh a stale selection, check committed effects by id, and correct a rejected input only after reading the current schema. Do not present a failure to read a document as a result about the document itself.",
    ),
    "recovery/stale": (
        "Stale input or target",
        "Reread current state and preserve the original decision boundary.",
        "When expected, digest, or selected project is stale, use a fresh read to identify the currently selected scope and actual target. Do not reapply an old approval or evaluation automatically. For guide STALE use nextSection and the new digest for that language. For a routing issue check the connection guide and intended installation. Read fixed historical content using its authorized exact reference.",
    ),
    "recovery/unknown": (
        "Unknown write effect",
        "Check the original operation before trying again.",
        "After a transport loss, unknown response or uncertain save, read kmad_operation_read with the same operationId and inspect the current head. A committed result is not a retry invitation; an unknown effect is not a pass or fail. Use only the same exact arguments and operationId where the applicable contract permits a retry. Immediate BUSY before execution calls for identical bounded retries. Do not change the operation ID to get around an unknown or concurrent result.",
    ),
    "recovery/invalid-input": (
        "Invalid input and current schemas",
        "Read the contract and correct the indicated input.",
        "Use the actual connection's tools/list and schemaFor for the complete schema if needed. Read error.details for the exact path, expected condition and recovery. Use the correct read expected and write workData.expected; do not edit a copied ref or digest. A known input rejection and an unknown write result require different handling. An auth or authority failure needs the correct assignment or connection, not repeated submissions.",
    ),
    "recovery/findings": (
        "Address findings and basis mismatches",
        "Preserve the finding and return to the minimal appropriate repair.",
        "Record the exact prior finding, evidence and its relevance. State whether it is resolved with evidence, held with justification and authority, or unresolved. Material failures, unavailable grounds and important unknowns stop the dependent step. Use priorDisposition with the exact required prior reference and reason when shown. Keep renewed review and Operator decisions bound to the changed target.",
    ),
    "reference": (
        "Rules, read contracts, and limits",
        "Choose the reference for the actual evidence or interface.",
        "Use the current canonical Rules, tool schema and required evaluation request to determine the governing constraints. Operational guide prose, UI summaries, credentials and machine payloads have different purposes. Follow the applicable read-only, file, or transport details.",
    ),
    "reference/authority": (
        "Normative rules and current authority",
        "Read exact Rules and basis rather than relying on a summary or digest.",
        "Use the complete RuleSet from the exact submission and preserve its ID, revision and digest. The Rules address Minimum Sufficient Mechanism, Layer A/B Boundary, No Unjustified Intermediation, Operator-approved Basis Primacy, and Evidence Proportionality. Compare the actual decision and current clearance. A guide digest identifies an edition of the guide; recordDigest, requestDigest, viewDigest and clearance refer to their own runtime contract. A digest itself grants no authority.",
    ),
    "reference/remote": (
        "Remote reads and outcome lookup",
        "Use current Remote scope, pagination and committed-result checks.",
        "Read the published Remote catalog and use its normal transport and credentials. Bind expected to the current connection. Preserve copyable refs, page and content digests and compare the complete result when required. A pending or unknown response needs operation lookup, not a new write. Distinguish a public projection or partial page from canonical, complete evidence.",
    ),
    "reference/files": (
        "Target files",
        "Read or edit only files within the authorized Target scope.",
        "Read the selected and authorized scope from the current Core connection. Use relative paths and the guarded Target interfaces. Follow expected hashes and appropriate write rules for atomic or compared changes. Confirm exact file overlaps and ownership before editing. Do not use generated paths to bypass restrictions; retained artifacts and history remain separate from the working target.",
    ),
    "reference/file-input": (
        "Submit an authorized file input",
        "Use the normal submission schema for a retained file-backed payload.",
        "Create content under the allowed Target scope and record the exact path, digest, size and area as the current schema requires. Use the supported fileInput alternative to the inline payload where appropriate, not both. Keep the intended subject, role and current expected. Verify the response and record the attached material scope without inferring content was used successfully until read back.",
    ),
    "reference/selected-read": (
        "Read a fixed record after selection changes",
        "Use exact fixedRead, selected fields, and complete pages.",
        "Preserve an issued fixedRead unchanged when using it, including its reference and session constraints. Read a whole record or a supported field and follow page offsets using the returned digest. Date and role checks remain independent. A fixed read establishes the saved record, not a new live observation, authorization, or current approval. Match exact version and scope before reusing it.",
    ),
    "reference/limits": (
        "Capabilities and evidence limits",
        "Keep implemented behavior, observations, and future plans distinct.",
        "Compare declared capability with real tool behavior and observed runtime. Mark important untested paths, coverage and limitations. A saved material proves what was captured within its scope. Device, role, support for files, protocol and relationship to the active project may still need authenticated confirmation. Do not turn test automation, historical evidence or a template into an Operator decision.",
    ),
}
