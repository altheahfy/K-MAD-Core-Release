const catalog = Object.freeze({
  detailNoObservations: ["この提出から参照する観測材料は未記録です。", "No observation material is recorded for this submission."],
  detailObservationHistory: ["観測履歴を読む", "Read observation history"],
  detailPriorRecordUnavailable: ["確認不能。再取得してください", "Unavailable. Refresh and read again."],
  detailAfterApproval: ["承認後", "After approval"],
  detailEarlierApproval: ["以前の承認版を読む", "Read earlier approval"],
  detailRecordedBeforeDue: ["期限前の記録", "Recorded before the due stage"],
  detailDue: ["期限", "Due"],
  detailResultAtApproval: ["承認時の結果", "Result at approval"],
  detailNoEntry: ["行なし", "No entry"],
  detailLatest: ["最新の評価", "Latest evaluation"],
  detailNoLatestResult: ["最新評価に記載なし", "No entry in the latest evaluation"],
  detailNoEvaluation: ["未評価", "No evaluation"],
  detailFailThisRevision: ["この版のFAIL", "FAIL for this revision"],
  detailOtherRevision: ["別の版・工程への報告", "Report for another revision or stage"],
  detailTargetUnverified: ["対象版を確認できない", "Target revision unverified"],
  detailReadSource: ["元の記録を読む", "Read source entry"],
  detailSource: ["出所", "Source"],
  detailUncertainty: ["保留理由", "Uncertainty"],
  detailMultipleCandidates: ["複数候補", "Multiple candidates"],
  detailNoCandidate: ["該当候補なし", "No candidate"],
  detailIncompleteEvidence: ["根拠不足", "Incomplete evidence"],
  detailApplicabilityUnknown: ["適用不明", "Applicability unknown"],
  detailTargetRevision: ["対象版", "Target revision"],
  detailOriginalReason: ["元記録の理由", "Reason from the original record"],
  detailApprovalExists: ["この版への承認記録があります", "An approval is recorded for this revision."],
  detailTestsPlan: ["試験計画", "Test plan"],
  detailActual: ["実施結果", "Actual"],
  detailAnswer: ["回答", "Answer"],
  detailEvaluationMeaning: ["以下はこの本人判断の時点で採用された評価です。", "The evaluations below were used for this Operator decision."],
  detailEvaluation: ["評価", "Evaluation"],
  detailConditionResultsSource: ["条件結果の出所", "Source of condition results"],
  detailConditionAtDecision: ["本人判断に保存された当時の結果", "Results saved with the Operator decision"],
  detailConditionAtRecord: ["この記録に保存された結果", "Results saved with this record"],
  detailConditionCurrentAndApproval: ["現在の照合結果と、この提出版の承認時に保存された本人確認結果", "Current verification and Operator checks saved at approval of this submission"],
  detailConditionCurrentProposal: ["現在案のlive照合結果（採用時の結果とは別）", "Live verification for the current proposal (separate from the results used at approval)"],
  detailFormalAggregate: ["正式照合の集約", "Formal verification summary"],
  detailSubsequentFindings: ["後発所見・処置は別途確認", "Check subsequent findings and follow-up separately."],
  detailConditionRequirement: ["確認する目的と条件", "Requirement and purpose"],
  detailConditionAssessor: ["担当・期限・証拠方式", "Assessor, due stage and evidence method"],
  detailUnspecified: ["未指定", "Unspecified"],
  detailConditionApplicability: ["適用状態・理由", "Applicability and reason"],
  detailNoReason: ["理由の記録なし", "No reason recorded"],
  detailConditionTarget: ["条件の対象", "Condition target"],
  detailConditionScopeMissing: ["対象の専用欄なし。条件原文と関連資料を確認してください。", "No separate scope is recorded. Check the original requirement and related materials."],
  detailConditionResult: ["結果", "Result"],
  detailConditionDueLater: ["後段の期限で確認する条件", "Condition to verify at a later stage"],
  detailConditionNoResult: ["この表示対象に結果の記録なし", "No result is recorded for this displayed target"],
  detailRecordedContributors: ["保存された寄与者", "Recorded contributors"],
  detailLineage: ["寄与の把握", "Contribution history"],
  detailLineageUnknown: ["不明な系譜があります。「寄与なし」とは確認されていません。", "Part of the contribution history is unknown. Non-contribution has not been verified."],
  detailCrossInstallation: ["設置をまたぐ非寄与の自己宣言（本人の申告）", "Self-reported non-contribution across installations"],
  detailRetainedCheckBasis: ["評価基礎は更新済み。新しい判断への再利用は別途確認します。", "The assessment basis has been updated. Verify reuse eligibility before a new decision."],
  detailCurrentBasisMatches: ["現在の根拠に一致", "Matches the current basis"],
  detailCurrentBasisRecheck: ["根拠の再確認が必要", "The basis needs rechecking"],
  detailCurrentEligibilityUnknown: ["現在利用可否を確認できません", "Current eligibility could not be verified."],
  detailDecision: ["決定", "Decision"],
  detailDecisionMeaning: ["決定の意味", "What the decision means"],
  detailImplementationMeaning: ["この提出結果を受理し、この版の実装を承認します。最終Completionは別に判断します。", "This accepts the submitted result and approves this implementation revision. Final Completion is a separate decision."],
  detailCompletionMeaning: ["この対象版の成果確認をもって最終完了を判断します。", "Decide final Completion based on the outcome confirmation for this revision."],
  detailFixMeaning: ["このPlanを後続工程の基礎としてFIXします。", "FIX this Plan as the basis for subsequent stages."],
  detailDesignMeaning: ["このPlanに基づく設計を承認します。", "Approve the Design based on this Plan."],
  detailReadBasis: ["この版の基礎を読む", "Read the basis for this revision"],
  detailBasisUnavailable: ["基礎を取得できません", "Basis unavailable"],
  detailReadFailed: ["取得できません・再取得してください", "Unable to load. Refresh to try again."],
  detailNoCheckThisRevision: ["この版は未実施・未評価", "This revision has no completed check or evaluation"],
  detailRulesOriginal: ["5 Rules原文", "Original text of the five Rules"],
  detailRulesUnavailable: ["この対象版に一致する原文を取得できません。現在の原文では代用しません。", "The original Rules for this revision are unavailable. The current Rules are not substituted."],
  detailHistoricalConditionMissing: ["記録なし（承認当時の契約）", "No record under the contract at approval"],
  detailApprovalContract: ["承認記録の扱い", "How the approval record is treated"],
  detailHistoricalApprovalContract: ["承認当時の契約による記録です。現契約の追加要件によって、この承認の効力は変わりません。下流の新しい判断では現契約の要件を確認します。上位基礎の変更による現在性は別途確認します。", "This record follows the contract in effect at approval. Additional requirements under the current contract leave that decision in effect. Check current requirements for new downstream decisions and verify currentness separately if the upstream basis changed."],
  detailConditionReviewReason: ["条件定義のレビュー理由", "Reason for the condition definition review"],
  detailCurrentQualification: ["現在の判断資格", "Current decision eligibility"],
  detailEligibilityMet: ["評価要件を充足（承認時に再確認）", "Evaluation requirements met (rechecked at approval)"],
  detailEligibilityMissing: ["不足あり", "Requirements unmet"],
  detailReviewerConditions: ["Reviewer：条件定義の必要十分性、判断理由、対象集合の一致を確認してください。", "Reviewer: verify the condition definitions, reasoning, and exact condition set."],
  detailReviewerPrior: ["Reviewer：前段所見への処置を確認してください。", "Reviewer: verify the disposition of prior findings."],
  detailAuthorBasis: ["Author：現在の基礎と条件を確認し、必要な改訂を提出してください。", "Author: check the current basis and conditions and submit any required revision."],
  detailAuthorEvidence: ["Author／Reviewer：参照資料と証拠が利用できるか確認してください。", "Author or reviewer: check that materials and evidence are available."],
  detailReviewerIndependence: ["Reviewer：非寄与の申告と担当資格を確認してください。", "Reviewer: verify the non-contribution statement and eligibility."],
  detailReviewerRules: ["Reviewer：対象のRule Setと各Ruleの判断を確認してください。", "Reviewer: verify the applicable Rule Set and each Rule judgment."],
  detailReviewerObservations: ["Reviewer：この対象を独立に観測し、根拠を記録してください。", "Reviewer: observe this target independently and record the evidence."],
  detailReviewerDue: ["Reviewer：期限が到来した確認条件の実施結果を確認してください。", "Reviewer: check results for conditions that are due."],
  detailReviewerTechnical: ["Reviewer：技術レビューの結果を確認してください。", "Reviewer: verify the technical review result."],
  detailReviewerScope: ["Reviewer：現在の対象の評価内容・確認範囲・限界を確認してください。", "Reviewer: verify the current target's evaluation, scope, and limits."],
  detailNextCheck: ["次の担当と確認事項", "Next owner and items to verify"],
  detailWork: ["仕事", "Work"],
  detailMessages: ["連絡", "Messages"],
  detailReadMore: ["続きを読む", "Read more"],
  detailWorkPending: ["未着手", "Pending"],
  detailWorkAccepted: ["対応中", "In progress"],
  detailWorkReported: ["報告済み", "Reported"],
  detailWorkConfirmed: ["確認済み", "Confirmed"],
  detailWorkBlocked: ["停止中", "Blocked"],
  detailWorkWithdrawn: ["撤回済み", "Withdrawn"],
  detailAssignedTo: ["担当", "Assigned to"],
  detailUnassigned: ["未割当", "Unassigned"],
  detailReferencedWork: ["参照された仕事", "Referenced work"],
  detailLinkedMessage: ["関連資料への連絡", "Message about related material"],
  detailReadContentHistory: ["内容・履歴を読む", "Read contents and history"],
  detailNoWork: ["登録された仕事はありません。", "No work is recorded."],
  detailNoMessages: ["連絡はまだありません。", "No messages are recorded yet."],
  detailReadMoreFailed: ["続きを取得できません", "Unable to load more"],
  detailReferenceReload: ["取得不能・参照原本を確認して再取得してください", "Unavailable. Check and reload the original record."],
  detailEvidenceScope: ["独立評価の確認範囲（後続保証の実証とは別）", "Independent review scope (separate from verification of later assurances)"],
  detailNoLinkedEvaluation: ["このrequestに結び付く評価はありません。", "No evaluation is linked to this request."],
  detailSourceSelected: ["選択中の原典", "Selected source"],
  detailRefreshSource: ["表示を更新したため再取得してください", "The display was refreshed. Reload the source."],
  detailReloadSource: ["選択した原典を再取得", "Reload selected source"],
  matrixAdopted: ['採用済み', 'Adopted'],
  matrixDraft: ['未承認Draft', 'Unapproved draft'],
  matrixDraftReview: ['採用前レビュー', 'Review before adoption'],
  matrixDraftUnsaved: ['未保存working', 'Unsaved working revision'],
  matrixDraftSaved: ['保存済み', 'Saved revision'],
  matrixOfficialView: ['承認済：正式記録の表示です。UNASSESSEDは未評価を意味します。', 'Approved: showing official records. UNASSESSED means the cell has not been assessed.'],
  matrixCellHelp: ['交点を選ぶと、意味・成立条件・根拠を確認できます。', 'Select a cell to see its meaning, acceptance conditions, and rationale.'],
  matrixNoGaps: ['記録されたGapはありません。', 'No gaps are recorded.'],
  matrixCurrentGaps: ['現在のGap', 'Current gaps'],
  matrixProposedGaps: ['案のGap・未反映（GAP以外の対象は例外）', 'Proposed gaps (unapplied). Proposed changes to other statuses are exceptions.'],
  matrixStoredGaps: ['保存されたGap（非current）', 'Saved gaps (not current)'],
  matrixNonCurrent: ['非current評価', 'Assessment not current'],
  matrixUnavailable: ['取得不能 — REFRESH_REQUIRED', 'Unavailable — REFRESH_REQUIRED'],
  matrixBindingMismatch: ['対応不一致', 'Definition and Assessment mismatch'],
  matrixCountsSuspended: ['DefinitionとAssessmentの対応を確認できません。通常の集計・Gap移動を停止しています。', 'The Definition and Assessment binding could not be verified. Counts and gap navigation are unavailable.'],
  matrixActions: ['Project操作', 'Project actions'],
  matrixNoProposal: ['評価案・成果反映案なし', 'No Assessment or Feedback proposal'],
  matrixOfficialAssessment: ['正式Assessment — 保存された評価', 'Official Assessment — saved evaluation'],
  matrixOfficialNonCurrent: ['正式Assessment — 保存された評価（非current）', 'Official Assessment — saved evaluation (not current)'],
  matrixProposedCell: ['このCellは案の対象です', 'This cell is in the proposal.'],
  matrixUnchangedCell: ['このCellは案の対象外・正本の値です', 'This cell is outside the proposal. Showing the official value.'],
  matrixActorAttribution: ['帰属のみ', 'attribution only'],
  matrixProposedAssessment: ['案の評価（未反映）', 'Proposed assessment (unapplied)'],
  matrixProposedGap: ['案のGap', 'Proposed gap'],
  matrixProposedReason: ['案の評価理由', 'Proposed assessment reason'],
  matrixCellMeaning: ['Cellの意味', 'Cell meaning'],
  matrixNotACellReason: ['Not a Cell — NOの理由', 'Not a Cell — reason for NO'],
  matrixCellConditions: ['成立条件', 'Acceptance conditions'],
  matrixCellSources: ['採用source / Draftの根拠', 'Adopted source / draft rationale'],
  matrixEvidenceClass: ['根拠の区分', 'Evidence category'],
  matrixDraftCandidate: ['Draftでの初期候補（正式評価ではない）', 'Initial draft candidate (not an official assessment)'],
  matrixReferences: ['参照した出所', 'Sources consulted'],
  matrixNoSources: ['出所の登録なし', 'No sources are recorded.'],
  liveRecordsAfterApproval: ['承認後の記録（通常読取り）','Live records after approval'],
  conditionFailEntries: ['条件別のFAIL記録','Per-condition FAIL entries'],
  conditionFailCount: ['条件ごとに記録されたFAILを1行ずつ数えます。同じ報告に2行あれば2件です。','Each condition FAIL row counts once. Two FAIL rows in one report count as two entries.'],
  verifiedEntriesOnly: ['確認できた分のみ','Verified entries only'],
  followUpCondition: ['処置は改訂資料と独立レビューで確認してください。','Check the revision and independent review for follow-up.'],
  filterStage: ['工程で絞込み','Filter by stage'],
  filterRound: ['roundで絞込み','Filter by round'],
  filterOutcome: ['Outcomeで絞込み','Filter by Outcome'],
  planDetails: ['Plan詳細','Plan details'],
  emptySavedValue: ["空の保存値", "Empty saved value"],
  matrixViewLabel: ["Matrixの表示", "Matrix view"],
  outcomeViewLabel: ["Outcomeの表示", "Outcome view"],
  identityDetails: ["識別情報", "Identity details"],
  proposalGrounds: ["表示している案の理由・根拠", "Reasons and grounds for the displayed proposal"],
  operatorUseCheck: ["実際に使用して確認した：", "I verified through actual use: "],
  operatorRequirementCheck: ["要件を確認した：", "I verified the requirement: "],
  reviewSubmission: ["提出内容と評価を読む", "Read the submission and its evaluation"],
  revisionAlreadyApproved: ["この版は承認済みです", "This revision is approved"],
  openSubmissionToReview: ["内容を開くと、現在の資料と評価を確認します", "Open to read current materials and evaluation"],
  verifyAndApprove: ["内容を確認して承認", "Review the contents and approve"],
  unableToRead: ["取得できません", "Unable to read"],
  unableToConfirm: ["確認できませんでした", "Unable to confirm"],
  roleStageNotCurrent: ["現在未確認・再取得", "Current status unverified. Reload."],
  refreshCurrentValues: ['現在値を再取得してください', 'Reload the current status.'],
  projectLoading: ['Projectを読み込んでいます…', 'Loading project…'],
  projectSwitching: ['Projectを切り替えています…', 'Switching projects…'],
  projectLoadFailed: ['読み込みを完了できませんでした。更新して再確認してください。', 'The project could not be loaded. Refresh to check again.'],
  projectLoadTimeout: ['READ_TIMEOUT — 再Openが必要な場合があります', 'READ_TIMEOUT — You may need to reopen the project.'],
  reloadCurrentStage: ["現在の工程を再取得してください", "Reload the current stage"],
  completedAssessmentNotice: ["評価更新後／当時の周回は完了。次Outcome判断へ", "Assessment updated. The prior cycle is complete. Decide the next Outcome."],
  verdict: ["判定", "Verdict"],
  historyFilters: ["履歴の絞込み", "History filters"],
  selectOutcome: ["Outcomeを選択", "Select Outcome"],
  noCurrentMatrixCell: ["現在のMatrixにありません", "Absent from the current Matrix"],
  primaryTarget: ["主な対象", "Primary target"],
  supportingTarget: ["関連する対象", "Supporting target"],
  savedFullText: ["保存された全文", "Saved full text"],
  originalProse: ["原文", "Original text"],
  currentBasisCheck: ["正式基礎の再確認", "Verify the official basis"],
  unknownState: ["状態不明", "Status unknown"],
  fixedResult: ["成立（FIX時）", "Established at FIX"],
  fixedDecision: ["FIX済", "FIXED"],
  evidencePreparation: ["資料準備待ち・応答が必要", "Waiting for evidence and a response"],
  evaluationEvidenceUnavailable: ["評価資料を確認できません", "Evaluation evidence unavailable"],
  evaluationUnavailable: ["評価を確認できません", "Evaluation unavailable"],
  unevaluatedRules: ["未評価のRuleあり", "Some Rules are unevaluated"],
  passButFixUnmet: ["5 Rules PASS・確定条件未成立", "Five Rules PASS. Decision requirements remain unmet."],
  refixPending: ["再FIX待ち", "Awaiting repeat FIX"],
  fixedPass: ["PASS（FIX時）", "PASS at FIX"],
  reviewDetailUnavailable: ["理由未確認", "Reason unverified"],
  warningResubmit: ["資料を再取得してください", "Reload the materials"],
  progressStage: ["工程", "Stage"],
  authorSubmission: ["提出（Author）", "Submission (Author)"],
  reviewerEvaluation: ["独立レビュー（Reviewer）", "Independent review (Reviewer)"],
  operatorApprovalColumn: ["Operator承認", "Operator approval"],
  stageProgress: ["工程の進捗", "Stage progress"],
  approvalSubmission: ["承認時の提出を表示しています。", "This is the submission used at approval."],
  submissionNeedsCheck: ["現在の提出資料には確認事項があります。承認時の記録とは区別して「根拠・詳細」を確認してください。", "Check Grounds and details for issues with the current submission. The record used at approval is separate."],
  approvalReview: ["承認時に用いたレビューを表示しています。新たな判断への利用可否とは別です。", "This review was used at approval. Eligibility for a new decision is separate."],
  reviewReuseUnmet: ["現在の資料・条件による再利用要件は未成立です。承認時のPASSを新たな承認には流用しません。", "Current materials and conditions do not qualify for reuse. The PASS at approval is unavailable for a new approval."],
  currentAtRead: ["この読取時点の現在性を確認", "Current at the time of reading"],
  availabilityNotEstablished: ["現在利用可否：未成立／未確認", "Current eligibility is unmet or unverified"],
  actual: ["実装結果", "Actual"],
  scopeOfIndependentReview: ["独立確認範囲", "Independent review scope"],
  actualLimitsMissing: ["限界（作者の申告）：独立した欄は未記録。提出本文を参照してください。", "Author's limits: no separate field is recorded. See the submission."],
  readGroundsBeforeApproval: ["報告原文は提出・独立レビュー各セルの「根拠・詳細」で確認できます。詳細だけで判断できなければ今は承認せず、必要な原典を確認してください。", "Read the original submission and independent review under Grounds and details in their respective cells. If the details are insufficient, defer approval and check the source records."],
  reviewTotalMissing: ["この提案の評価記録：総件数の独立欄は未記録。保存日時は各原典に表示。", "Review records for this proposal: no total is recorded separately. See each source record for its timestamp."],
  savedRoundBasis: ["round・basis参照（保存された記録）", "Round and basis references (saved records)"],
  basisAndHistory: ["この版のbasisは提出の「根拠・詳細」、過去の版は下の履歴から確認できます。", "Find this revision's basis under Grounds and details for the submission. Find prior revisions in the history below."],
  productionAcUnverified: ["本番AC：総合達成は未確認。実装結果の受理・実装承認は最終Completionではありません。", "Overall production acceptance criteria remain unverified. Accepting Actual and approving implementation are separate from final Completion."],
  actualReviewChecks: ["提出結果・独立レビュー・確認内容", "Actual, independent review and checks"],
  operatorUseBeforeApproval: ["承認前に必要な実物確認があります。担当Agentに確認のガイドを依頼し、結果を踏まえて承認してください。未確認や問題があれば、今は承認しないでください。", "Real-use checks are required before approval. Ask the assigned agent for guidance and consider the results. Defer approval if any check is outstanding or shows a problem."],
  implementationApprovalMeaning: ["承認すると、この提出結果を正式証拠として受理し、この版の実装を承認します。最終Completionの決定ではありません。", "Approval accepts the submitted result as formal evidence and approves this implementation revision. Final Completion is a separate decision."],
  approvalDetailsUnavailable: ["承認に必要な詳細が取得できません。再取得してください。", "The details required for approval are unavailable. Reload them."],
  confirmImplementation: ["実物を確認して結果を受理・実装承認…", "Review the actual result, accept it and approve implementation…"],
  confirmDesign: ["設計を確認して承認…", "Review and approve Design…"],
  currentCompletion: ["現在のCompletion", "Current Completion"],
  currentTarget: ["現在の対象", "Current target"],
  accepted: ["受理済み", "Accepted"],
  completionFinal: ["最終Completion確定済み", "Final Completion recorded"],
  recordsAtApproval: ["採用時の記録", "Record at approval"],
  completionConfirm: ["COMPLETEを確認する", "Review the COMPLETE decision"],
  completionTargetLoading: ["現在の判断対象を確認しています。", "Checking the current decision target."],
  reloadTarget: ["対象を再取得してください。", "Reload the target."],
  openObservationEvidence: ["観測の根拠を開く（Plan / Design・履歴）", "Open observation evidence (Plan / Design and history)"],
  submissionsWorkMessages: ["提出・仕事・連絡", "Submissions, work and messages"],
  identityAndSource: ["識別情報・出所", "Identity and provenance"],
  noProposal: ["案なし", "No proposal"],
  outcomeHeading: ["Outcome — 成果", "Outcome"],
  routeHeading: ["Route — 経路", "Route"],
  scopeHeading: ["Scope — 対象範囲", "Scope"],
  deferredHeading: ["Deferred — 今回見送るもの", "Deferred"],
  outcomeSource: ["選定したCell・出所", "Selected cells and provenance"],
  noSelectedCell: ["直接採用・選定したCellの記録なし", "Direct adoption. No selected cell is recorded."],
  reaffirmOutcome: ["Outcomeを再確認…", "Reaffirm Outcome…"],
  cancelOutcome: ["Outcomeを取り消す…", "Cancel Outcome…"],
  outcomeCancelled: ["取消済み・Current Outcomeなし", "Cancelled. There is no current Outcome."],
  cancelledOutcome: ["取り消されたOutcome", "Cancelled Outcome"],
  panelStatus: ["Panelの状態", "Panel status"],
  finishFeedback: ["当時の完了決定を保持しています。Feedbackにより評価基礎が更新されています。現在MatrixのGap分析・次Outcome判断へ進んでください。最新基礎への再利用資格とは別です。", "The recorded Completion decision is retained. Feedback updated the Assessment basis. Continue with gap analysis on the current Matrix and the next Outcome decision. Eligibility under the updated basis is separate."],
  submissionRetainedAfterFeedback: ["承認時の提出を表示しています。Feedbackによる評価更新後も当時の完了を保持しています。", "This is the submission used at approval. The historical Completion decision remains recorded after Feedback updated the Assessment."],
  evaluationAtApproval: ["承認時に用いた評価です。新しい判断への利用可否とは別です。", "This evaluation was used at approval. Eligibility for a new decision is separate."],
  checkSubmissionSources: ["参照資料の状態を確認", "Check the referenced materials"],
  checkSubmissionCurrency: ["提出の現在性を確認", "Check whether the submission is current"],
  checkSubmissionBasis: ["Author・Creator：採用基礎と提出版の対応を確認してください。", "Author and creator: verify that the submission revision matches the adopted basis."],
  checkSavedDocuments: ["提出は保存されています。参照資料の変更・取得状態を確認してください。基礎の不一致とは別の確認です。", "The submission is saved. Check whether its references changed and can still be read. Basis mismatch is a separate check."],
  checkSavedSubmission: ["提出は保存されています。対象版・資料・条件の確認結果を参照してください。", "The submission is saved. Check the results for the target revision, materials and conditions."],
  currentValidityUnknown: ["現在性未確認（記録上の技術・5 RulesはPASS）", "Currentness unverified (technical result and five Rules show PASS in the saved record)"],
  reviewVerificationIncomplete: ["レビュー検証未完了（技術・5 RulesはPASS）", "Review verification incomplete (technical result and five Rules show PASS)"],
  reloadUnverified: ["確認できません・再取得", "Unverified. Reload."],
  reloadUnavailable: ["確認不可・再取得", "Unavailable. Reload."],
  waitRound: ["Waiting（対象round選択）", "Waiting for round selection"],
  waitIndependentReview: ["Waiting（独立レビュー）", "Waiting for independent review"],
  currentlyAvailable: ["現在利用可", "Currently eligible"],
  currentlyUnavailable: ["現在利用不可", "Currently ineligible"],
  currencyUnknown: ["現在性未確認", "Currentness unverified"],
  operatorConfirmedReviewRequired: ["本人確認済み（保存時 REVIEW_REQUIRED）", "Operator confirmed (saved verdict REVIEW_REQUIRED)"],
  awaitOperatorUse: ["本人の試用待ち", "Awaiting Operator use"],
  verify: ["要確認", "Verification required"],
  savedPassAcMismatch: ["要確認（保存時PASS・AC／所見不整合）", "Verification required (saved PASS, acceptance criteria or findings mismatch)"],
  waitResubmitWithdrawn: ["Waiting（再提出・撤回済み）", "Waiting for resubmission (withdrawn)"],
  waitResubmitUpdated: ["Waiting（再提出・対象更新）", "Waiting for resubmission (target updated)"],
  savedFail: ["保存時 FAIL", "Saved verdict FAIL"],
  rulesMismatch: ["Rule Set不一致", "Rule Set mismatch"],
  waitCompletionOperatorUse: ["Waiting（本人試用・COMPLETE判断）", "Waiting for Operator use and COMPLETE decision"],
  waitCompletionDecision: ["Waiting（COMPLETE判断）", "Waiting for COMPLETE decision"],
  retainedAfterAssessment: ["完了決定を保持／評価更新後・Gap分析へ", "Completion decision retained. Continue to gap analysis after the Assessment update."],
  retainedAndCompare: ["完了決定を保持／現在との差分を確認", "Completion decision retained. Check changes since that decision."],
  noRecord: ["記録なし", "No record"],
  unrecordedAtDecision: ["当時の記録なし", "No record at the time of decision"],
  unavailableAtDecision: ["当時の記録を取得できません", "The record at the time of decision is unavailable"],
  fixedAtCompletion: ["FIXED（完了時）", "FIXED at Completion"],
  unavailableReload: ["取得不能・再取得", "Unavailable. Reload."],
  currentStage: ["現在の工程", "Current stage"],
  currentStageUnknown: ["現在工程を確認できません・再取得", "The current stage is unverified. Reload."],
  fixReview: ["FIXを確認…", "Review FIX…"],
  confirmApproval: ["承認の確認…", "Review approval…"],
  recordedHistoryReadOnly: ["過去の固定記録（承認操作なし）", "Fixed historical record (read only)"],
  fixedAtApproval: ["採用時の固定記録", "Record fixed at approval"],
  currentProposal: ["現在案", "Current proposal"],
  viewTarget: ["閲覧対象", "Record on display"],
  missingDocument: ["この版には独立した文書として記録されていません。", "No separate document is recorded for this revision."],
  historyPick: ["この版を工程で読む", "Read this revision in its stage"],
  historySource: ["差分の比較元に選ぶ", "Select as comparison basis"],
  historyCompare: ["選択した比較元と比較", "Compare with selected basis"],
  historySelected: ["比較元に選択済み", "Selected as comparison basis"],
  historyNoMatch: ["該当する履歴はありません。", "No matching history."],
  historyNoMatchYet: ["この範囲に該当記録はありません。次の範囲を確認できます。", "No matching records in this page. Continue to the next page."],
  historyRetry: ["同じ条件で先頭から再取得", "Reload from the start with the same filters"],
  historyUnavailable: ["履歴を取得できません", "History unavailable"],
  historyRefUnavailable: ["参照を取得できません", "Reference unavailable"],
  historyDiff: ["保存値の差分", "Differences in saved values"],
  historyDiffUnavailable: ["差分を取得できません", "Comparison unavailable"],
  loadedHistoryOther: ["履歴行を取得できません・絞込み判定不能", "History row unavailable. The filter match is unknown."],
  showSelectedSource: ["選択した原典を再取得", "Reload the selected source record"],
  reviewOriginal: ["原典", "Source record"],
  historyOrder: ["履歴（kind順・時系列順ではありません）", "History grouped by record kind"],
  adoptedMaterials: ["採用済み資料", "Adopted material"],
  notAdopted: ["未採用", "Not adopted"],
  storedEvaluation: ["保存された評価", "Saved evaluation"],
  guidanceAfterCompletion: ["完了後の案内", "After Completion"],
  resultConfirmation: ["成果確認", "Outcome confirmation"],
  actualNotRecorded: ["受理済み実装の参照は未記録", "No reference to an accepted implementation is recorded"],
  strategyFinding: ["戦略所見", "Strategy finding"],
  approvalAtTime: ["当時の承認", "Recorded approval"],
  approvalEvaluation: ["採用時の評価記録です", "Evaluation recorded at approval"],
  scopeVerified: ["確認範囲", "Review scope"],
  reviewLimit: ["限界", "Limits"],
  nonContribution: ["非寄与の申告", "Non-contribution statement"],
  priorDisposition: ["前段所見の処置", "Disposition of prior findings"],
  reviewDecideNotPossible: ["決定できない理由", "Why a decision is unavailable"],
  verifyTargetPrerequisites: ["現在の対象と前提を確認してください", "Check the current target and prerequisites"],
  decisionAlreadyRecorded: ["同じ対象は決定済みです", "A decision is already saved for this target"],
  close: ['閉じる', 'Close'],
  cancel: ['キャンセル', 'Cancel'],
  stop: ['中止', 'Cancel'],
  back: ['戻る', 'Back'],
  open: ['開く', 'Open'],
  save: ['保存', 'Save'],
  refresh: ['更新', 'Refresh'],
  reload: ['再取得', 'Reload'],
  readonly: ['読取専用', 'Read only'],
  connection: ['接続情報', 'Connection information'],
  savedCounts: ['保存状態の集計', 'Saved assessment counts'],
  cellDetail: ['Cell詳細', 'Cell details'],
  chooseCell: ['Cellを選んで根拠を確認', 'Select a cell to inspect its grounds'],
  incomplete: ['未確認', 'Unverified'],
  unavailable: ['取得不可', 'Unavailable'],
  notRecorded: ['未記録', 'Not recorded'],
  none: ['なし', 'None'],
  noProject: ['開発対象プロジェクトが未設定です', 'No development project is selected'],
  selectProject: ['Projectを選択', 'Choose a project'],
  cellIntersection: ['交点の詳細', 'Matrix cell details'],
  projectInformation: ['Projectの情報・保存場所', 'Project information and storage'],
  projectContext: ['目的・背景・参照資料', 'Purpose, context and references'],
  draftAdoption: ['Draftの保存は正式採用ではありません。正式採用はProjectメニューで内容を確認して行います。', 'Saving the draft does not adopt it. Review it under Project to decide adoption.'],
  workingDraft: ['未承認Draftです。AIの更新はworkingを保持し、明示的な保存でsaved checkpointを作ります。保存は正式採用ではありません。', 'This draft is not adopted. AI edits update the working draft. An explicit save creates a checkpoint, and adoption is a separate decision.'],
  projectFileAndData: ['案／承認済の切替は閲覧のみです。Matrix改訂はProjectメニューから確認します。移動・復元にはProjectファイルと隣の.dataフォルダを一緒に保存してください。', 'Switch between proposed and approved records to inspect them. Review Matrix revisions in the Project menu. Keep the project file and adjacent .data folder together when moving or restoring it.'],
  unselected: ['未選択', 'No project selected'],
  projectStart: ['「File → 新しいProject」で名前と保存先を選ぶか、「File → 開く…」で既存の .kmad を開いてください。', 'Choose File → New project to select a name and folder, or File → Open… to open an existing .kmad file.'],
  projectConnect: ['新しく接続するAIには、インストール先のCONNECT_AI.mdを読ませてください。ファイルを読めないAIには、「Connection → 対象役割 → AI接続設定 → 新しいAIを接続する → ファイルを読めないAI向け案内」を渡せます。登録済みAIは「登録済みAIの設定と接続状況」から確認できます。', 'Give the new AI the installed CONNECT_AI.en.md. For an AI that cannot read files, use Connection → intended role → AI connection settings → Connect a new AI → Instructions for an AI that cannot read files. To check a registered AI, use Registered AI settings and connection status.'],
  noConnection: ['未接続 — 表示するプロジェクトはまだ選択されていません。', 'Disconnected. Select a project to view its Matrix.'],
  orphanTitle: ['現在の定義に存在しない保存記録', 'Saved records outside the current definition'],
  readOnlyNote: ['観測された保存状態です。評価・編集は行いません。', 'This view shows saved records. Assessment and editing are unavailable here.'],
  legacyViewerNote: ['Panel — この版では未提供　　Execution — この版では未提供', 'Panel and Execution are unavailable in this view.'],
  loading: ['取得中', 'Loading'],
  launchHelp: ['接続設定を指定して起動すると、成立済みプロジェクトのMatrixを読み取れます。接続設定・初期登録の画面は今後の対象です。', 'Launch with connection settings to read the Matrix of an established project. Connection setup and first-time registration are unavailable in this view.'],
  fileMenu: ['File', 'File'],
  viewMenu: ['View', 'View'],
  newProject: ['新しいProject', 'New project'],
  openProject: ['開く…', 'Open…'],
  importDraft: ['旧Draftを取り込む…', 'Import legacy draft…'],
  closeProject: ['Projectを閉じる', 'Close project'],
  quit: ['終了', 'Exit'],
  projectMoved: ['Projectの保存場所が変わりました。Projectメニューの「開発対象フォルダ…」で確認してください。', 'The project has moved. In the Project menu, choose Development folder… and confirm the folder.'],
  developmentFolder: ['開発対象フォルダ… / Development folder…', 'Development folder…'],
  adoptProject: ['Projectを正式採用…', 'Adopt project…'],
  matrixRevision: ['Matrix改訂を確認…', 'Review Matrix revision…'],
  adoptedSave: ['保存（採用済み・変更なし）', 'Save (adopted, no changes)'],
  judgement: ['判定', 'Verdict'],
  proposal: ['提案', 'Proposal'],
  evaluation: ['評価', 'Evaluation'],
  operatorDecision: ['本人決定', 'Operator decision'],
  operatorApproval: ['本人承認', 'Operator approval'],
  binding: ['紐付け', 'Binding'],
  round: ['round', 'Round'],
  details: ['根拠・詳細', 'Grounds and details'],
  plan: ['Plan', 'Plan'],
  design: ['設計', 'Design'],
  implementation: ['実装', 'Implementation'],
  completion: ['完了', 'Completion'],
  outcome: ['Outcome', 'Outcome'],
  assessment: ['評価', 'Assessment'],
  feedback: ['成果の反映', 'Feedback'],
  matrixRevisionStage: ['Matrix改訂', 'Matrix revision'],
  target: ['対象版', 'Target revision'],
  technical: ['技術判定', 'Technical verdict'],
  noPass: ['本人未承認', 'Operator approval pending'],
  approved: ['承認済み', 'Approved'],
  statusNow: ['現在の操作可否', 'Current availability'],
  next: ['次担当／作業', 'Next owner and action'],
  savedAt: ['保存日時', 'Saved at'],
  retained: ['当時の記録', 'Historical record'],
  history: ['履歴', 'History'],
  pastRecords: ['過去の版・round・判断を読む', 'Read earlier revisions, rounds and decisions'],
  loadHistory: ['履歴を取得', 'Load history'],
  nextHistory: ['次の履歴を読む', 'Read more history'],
  endHistory: ['履歴の末尾', 'End of history'],
  conditions: ['条件', 'Conditions'],
  countsUnknown: ['総件数は未確認', 'Total unverified'],
  previewFix: ['Plan FIXの確認', 'Confirm Plan FIX'],
  changeImpact: ['変更影響の評価', 'Change-impact assessment'],
  insufficientReason: ['現在の不足理由', 'Current blocking reason'],
  originalReason: ['理由の原文', 'Original reason'],
  unknownReason: ['理由を確認できません。対象の再取得または担当の照会を行ってください。', 'The reason could not be verified. Read the target again or check with the responsible participant.'],
  unknownOwner: ['担当未確認', 'Next owner unverified'],
  strategy: ['戦略担当', 'Strategy'],
  author: ['作者', 'Author'],
  reviewer: ['独立レビュアー', 'Independent reviewer'],
  operator: ['本人', 'Operator'],
  connectionSettings: ["AIの接続設定","AI connection settings"],
  filelessGuide: ["ファイルを読めないAI向け案内","Instructions for an AI that cannot read files"],
  guideCopied: ["初回接続ガイドをコピーしました。ファイルを読めないAIのチャットに貼り付けてください。","Initial connection instructions copied. Paste them into the conversation with the intended AI."],
  participantSettings: ["担当AIの設定","Participant settings"],
  displayName: ["表示名","Display name"],
  participantNotes: ["説明・引き継いだ会話と資料","Description, prior conversations and materials"],
  participantScope: ["実際に継承した内容だけ記録します。空欄は非寄与の証明にはなりません。","Record the materials actually inherited. A blank field does not establish non-contribution."],
  conversationSource: ["会話・起動先の説明（空欄なら表示名を使用）","Conversation or launch context (defaults to display name)"],
  independence: ["寄与・継承・独立性の説明","Contributions, inherited work, and independence"],
  originalReferences: ["原会話・資料の参照（1行1件）","Source conversations and material references (one per line)"],
  reviewContents: ["内容を確認する","Review details"],
  httpsTarget: ["HTTPS接続先","HTTPS endpoint"],
  participantHttps: ["担当AIのHTTPS接続先","Participant HTTPS endpoint"],
  individualHttpsEndpoint: ["このAIのHTTPS接続先","This AI’s HTTPS endpoint"],
  savedHttps: ["HTTPS接続先の保存設定","Saved HTTPS settings"],
  refreshState: ["状態を更新","Refresh status"],
  stopShared: ["共有通信を停止して続ける…","Stop shared service and continue…"],
  startShared: ["共有通信を再開する","Restart shared service"],
  bindingTarget: ["対象の接続先","Target endpoint"],
  tailscaleHost: ["Tailscaleのホスト名","Tailscale hostname"],
  saveEndpoint: ["接続先を保存する…","Save endpoint…"],
  removeEndpoint: ["この接続先の設定を削除…","Remove this endpoint setting…"],
  routeCheck: ["公開経路の確認","Check endpoint routing"],
  inspectRoute: ["公開経路を確認・再照合","Verify endpoint routing"],
  copyPublic: ["接続情報をコピー（秘密なし）","Copy connection information (nonsecret)"],
  credentialPath: ["資格はConnectionの対象役割 → AI接続設定 → 登録済みAIの設定と接続状況 → 既存の接続設定を開くから供給します。新しい登録ではコネクターのURLと秘密欄を更新し、AIの実応答で役割とProjectを確認してください。","Provide credentials from Connection → intended role → AI connection settings → Registered AI settings and connection status → Open existing connection settings. For a new registration, update the connector URL and secret field, then verify role and project in a live response."],
  tunnelSettings: ["Tunnel設定","Tunnel settings"],
  tunnelStartup: ["OpenAI Secure Tunnel（stdio）。一度設定すれば、Coreの起動に連動できます。","OpenAI Secure Tunnel (stdio). Once configured it can start with Core."],
  checkingStatus: ["状態を確認中","Checking status"],
  tunnelId: ["既存のTunnel ID","Existing Tunnel ID"],
  verifiedClient: ["検証済みclient（v0.0.21）","Verified client (v0.0.21)"],
  chooseExecutable: ["実行ファイルを選択","Select executable"],
  runtimeKey: ["runtime APIキー","Runtime API key"],
  startupWithCore: ["このWindowsユーザーでキーを保存し、Coreと連動して起動する","Save the key for this Windows user and start it with Core"],
  saveAutoStart: ["連動設定だけ保存","Save startup preference only"],
  tunnelNotice: ["運転中はRemoteから接続できます。Coreを閉じると停止します。初回は以前の試験用Tunnel窓を閉じてください。同じTunnelを別PCと同時運転しないでください。","Remote can connect while the Tunnel is running. Closing Core stops it. For first setup, close any earlier test Tunnel window. Do not run the same Tunnel on two PCs at once."],
  saveStart: ["保存して開始","Save and start"],
  start: ["開始","Start"],
  serviceStop: ["停止","Stop"],
  deleteSavedKey: ["保存したキーを削除","Delete saved key"],
  stopThisRun: ["「停止」は今回の起動中の再起動を止めます。","Stop prevents restart in this Core session."],
  tunnelAutoHelp: ["次回の自動開始は連動設定に従います。連動OFFは次回の自動開始だけを止めます。","The startup preference controls the next Core start. Turning it off affects only the next automatic start."],
  tunnelKeyHelp: ["設定変更は停止後に行ってください。キーの作成・失効はprovider側で行います。Coreの役割コードはここへ入力しません。","Stop the Tunnel before changing settings. Manage key creation and revocation with the provider. Do not enter a Core role code here."],
  newName: ["新しい名称","New name"],
  confirmRename: ["名称の変更を確認…","Review name change…"],
  existingConnection: ["既存の接続設定を開く…","Open existing connection settings…"],
  reissueCredential: ["接続資格を再発行する…","Reissue connection credential…"],
  copyDiagnostic: ["相談用の接続状況をコピー","Copy connection status for troubleshooting"],
  aiName: ["AIの名称","AI name"],
  connectionMethod: ["接続方式","Connection method"],
  askTargetAI: ["接続したいAIの案内に従って選択","Choose with guidance from the intended AI"],
  localStdio: ["ローカル接続（stdio）","Local connection (stdio)"],
  remoteMcp: ["リモート接続（Remote MCP）","Remote connection (Remote MCP)"],
  communicationEnvironment: ["利用する通信環境","Communication environment"],
  chooseOne: ["選択してください","Select an option"],
  tunnelControls: ["Tunnelの設定と起動・停止…","Tunnel settings and start/stop…"],
  httpsStartup: ["Core起動時のHTTPS状態復元…","Restore HTTPS state at Core startup…"],
  copyCredential: ["接続資格をコピー…","Copy connection credential…"],
  copySecret: ["接続資格をコピー（秘密欄用）…","Copy credential for the secret field…"],
  receivedAiInformation: ["AIから受け取った情報がある場合","Information received from the AI"],
  aiCandidate: ["AIの記録候補","AI's proposed participant notes"],
  inspectCandidate: ["候補を確認する…","Review proposed notes…"],
  candidateNotice: ["AIの申告を本人が確認します。独立性の認定ではありません。","The Operator reviews the AI's statement. This does not establish independence."],
  disconnectAi: ["接続を解除する…","Disconnect AI…"],
  retainSettingsWhenRevoking: ["設定を残して資格だけ失効させる場合","When you need to retain settings and revoke only the credential"],
  retainSettingsHelp: ["通常の解除ではCore内の対象設定も整理します。停止に同意できない場合や設定を確認できない場合だけ使用します。","Disconnecting normally also removes the relevant Core settings. Use this option only if you cannot authorize a stop or verify the settings."],
  copyServeCommand: ['Serve コマンドをコピー','Copy Serve command'],
  serveCommandCopied: ['確認済みのServeコマンドをコピーしました。','Copied the verified Serve command.'],
  revokeCredentialOnly: ["設定を残して資格だけ失効させる…","Revoke the credential and retain settings…"],
  retirement: ["解除・整理の状態","Revocation and cleanup status"],
  cleanup: ["解除済みの個別設定","Settings for a revoked participant"],
  continueCleanup: ["残っている設定の整理を続ける…","Continue removing remaining settings…"],
  startHttps: ["共有HTTPSを起動する…","Start shared HTTPS…"],
  stopHttps: ["共有HTTPSを停止する…","Stop shared HTTPS…"],
  supportGuide: ["利用形態と復旧手順","Client setup and recovery"],
  moreAiInformation: ["AIから追加の情報を求められた場合","When the AI asks for another section"],
  pasteAiRequest: ["AIの指定を貼り付ける","Paste the AI's section request"],
  copySection: ["指定された情報をコピー","Copy requested section"],
  resolveRegistration: ["登録結果を確認する","Check registration result"],
});

export function displayText(language, key) {
  const pair = catalog[key];
  if (!pair) throw new Error(`Unknown display text key: ${key}`);
  return pair[language === 'en' ? 1 : 0];
}

let language = 'ja';
const bindings = new WeakMap();
const mounted = new Set();
const collected = new FinalizationRegistry(reference => mounted.delete(reference));

export function currentLanguage() {
  return language;
}

export function localize(node, value, attribute) {
  const render = typeof value === 'function' ? value : lang => displayText(lang, value);
  let entry = bindings.get(node);
  if (!entry) {
    const reference = new WeakRef(node);
    entry = { reference, fields: new Map() };
    bindings.set(node, entry);
    mounted.add(reference);
    collected.register(node, reference, reference);
  }
  entry.fields.set(attribute, render);
  apply(node, attribute, render);
  return node;
}

export function clearLocalization(node, attribute) {
  const entry = bindings.get(node);
  if (!entry) return;
  entry.fields.delete(attribute);
  if (!entry.fields.size) {
    collected.unregister(entry.reference);
    mounted.delete(entry.reference);
    bindings.delete(node);
  }
}

function apply(node, attribute, render) {
  const value = render(language);
  if (attribute) node.setAttribute(attribute, value);
  else node.textContent = value;
}

function update(next) {
  if (next !== 'ja' && next !== 'en') return;
  language = next;
  document.documentElement.lang = next;
  for (const reference of mounted) {
    const node = reference.deref();
    if (!node?.isConnected) continue;
    for (const [attribute, render] of bindings.get(node).fields) apply(node, attribute, render);
  }
}

export async function initializeDisplay() {
  if (!window.kmadDisplay) return;
  let notified = false;
  const unsubscribe = window.kmadDisplay.onDisplayLanguageChanged(next => {
    notified = true;
    update(next);
  });
  window.addEventListener('pagehide', unsubscribe, { once: true });
  let initial;
  try {
    initial = await window.kmadDisplay.displayLanguage();
  } catch {
    unsubscribe();
    return;
  }
  if (!notified) update(initial);
  for (const node of document.querySelectorAll('[data-display-text],[data-display-label]')) {
    if (node.dataset.displayText) localize(node, node.dataset.displayText);
    if (node.dataset.displayLabel) localize(node, node.dataset.displayLabel, 'aria-label');
  }
}

if (typeof document !== 'undefined' && document.documentElement?.dataset.displayStandalone !== undefined) {
  void initializeDisplay();
}

const impactReasons = new Map([
  ['A known comparison basis is unavailable.', '既知の比較基礎を取得できません。'],
  ['An upstream comparison basis is missing.', '前段の比較基礎が不足しています。'],
  ['Comparison material or evidence is unavailable or has changed.', '比較資料または証拠を取得できないか、内容が変わっています。'],
  ['Record the scope or reasoning for this comparison.', '比較する範囲と判断の理由を記録してください。'],
  ['The independent reviewer must record a resolved change-impact assessment.', '独立レビュアーが変更影響の評価結果を記録してください。'],
  ['A comparison basis exists; record the comparison or explain what is unknown.', '比較基礎があります。比較結果または不明な点を記録してください。'],
  ['Record the exact versions compared.', '比較した正確な版を記録してください。'],
  ['Comparison references must be distinct.', '比較参照を重複させないでください。'],
  ['Include every required comparison basis for this stage.', 'この工程で必要な比較基礎をすべて記録してください。'],
  ['The current subject cannot serve as its own comparison basis.', '今回の対象版とは別の比較基礎を指定してください。'],
  ['Record at least one affected result or decision.', '影響を受ける既存成果または決定を少なくとも一つ記録してください。'],
  ['Identify the affected prior result and its saved grounds.', '影響を受ける既存成果と保存済みの根拠を指定してください。'],
  ['Identify a prior result, separate from the current subject.', '今回の対象版とは別の既存成果を指定してください。'],
  ['Resolve the listed impacts under the impact state.', '影響の判定に沿って、挙げた影響ごとの処置を記録してください。'],
  ['The reassessment must name this exact subject version.', '再評価は今回の正確な対象版を指定してください。'],
  ['A passing reassessment is required for each impact.', '影響ごとに要件を満たす再評価が必要です。'],
  ['Reused Rule results must be distinct.', '再利用するRuleの判定を重複させないでください。'],
  ['Reused Rule results must be PASS in this evaluation.', '再利用するRuleの判定は今回の評価でPASSが必要です。'],
  ['Record the evidence for this reassessment.', '今回の再評価に使った証拠を記録してください。'],
]);

export function localizedIssue(language, issue) {
  const conditionReview = /^\/conditionDefinitionReview(?:\/|$)/.test(issue.path || '');
  const englishReviewerMessage = conditionReview && issue.message?.startsWith('Reviewer: ');
  const actor = ['strategy', 'author', 'reviewer', 'operator'].includes(issue.nextActor)
    ? displayText(language, issue.nextActor)
    : displayText(language, englishReviewerMessage ? 'reviewer' : 'unknownOwner');
  const impact = /^\/changeImpact(?:\/|$)/.test(issue.path || '');
  const knownImpact = impact && impactReasons.get(issue.message);
  const expectedEvaluation = /^\/evaluations\//.test(issue.path || '') && issue.message === 'Required evaluation absent';
  const expectedCondition = /^\/conditions\//.test(issue.path || '') && issue.message === 'Required assessor result not established';
  const known = knownImpact || (expectedEvaluation && '必要な評価が記録されていません。')
    || (expectedCondition && '指定された担当の確認結果が不足しています。')
    || (englishReviewerMessage && '条件定義の独立レビューの対象・判定・理由を確認してください。');
  const reason = known ? (language === 'en' ? issue.message : known) : displayText(language, 'unknownReason');
  return { title: `${actor}: ${englishReviewerMessage&&language==='en'?reason.slice(10):reason}`,
           original: knownImpact||expectedEvaluation||expectedCondition ? null : issue.message || issue.code || null };
}

export function historySummary(language, row) {
  const ref = row.ref;
  const body = row.body;
  const stageKey = row.stage === 'matrix-revision' ? 'matrixRevisionStage' : row.stage;
  const stage = ['plan', 'design', 'implementation', 'completion', 'outcome', 'assessment', 'feedback', 'matrixRevisionStage'].includes(stageKey)
    ? displayText(language, stageKey) : displayText(language, 'incomplete');
  const kind = { subject: 'proposal', evaluation: 'evaluation', decision: 'operatorDecision', binding: 'binding' }[ref.kind];
  const category = kind ? displayText(language, kind) : ref.kind;
  const subject = ref.kind === 'subject' ? ref : body?.subjectRef;
  const target = subject && Number.isInteger(subject.revision) ? `${stage} r${subject.revision}`
    : `${stage} / ${displayText(language,'notRecorded')}`;
  const verdict = ref.kind === 'evaluation' && typeof body?.verdict === 'string' ? body.verdict : null;
  const approve = ref.kind === 'decision' && body?.action === 'approve' && body?.operatorConfirmed === true;
  const decision = approve ? displayText(language, 'approved') : ref.kind === 'decision' ? body?.action : null;
  const saved = typeof body?.createdAt === 'string' ? body.createdAt : null;
  return [
    `${category} r${ref.revision}`,
    `${displayText(language, 'target')}: ${target}`,
    verdict || decision,
    saved,
    row.roundId && `${displayText(language, 'round')} ${row.roundId}`,
  ].filter(Boolean).join(' / ');
}

const workflowLabels = new Map([
  ['未到達','Not reached'], ['状態を確認できません・再取得','Status unverified. Reload.'],
  ['取得不能','Unavailable'], ['取得不可','Unavailable'], ['判定不明','Verdict unknown'],
  ['撤回済み','Withdrawn'], ['案は撤回済み','Proposal withdrawn'], ['提案済み','Proposed'],
  ['案待ち','Waiting for proposal'], ['未提出','Not submitted'], ['未実施','Not performed'],
  ['未確定','Undecided'], ['未評価','Not evaluated'], ['未レビュー','Not reviewed'],
  ['独立レビュー未実施','Independent review pending'], ['独立評価待ち','Independent evaluation pending'],
  ['現在の基礎と不一致・改訂確認','Basis has changed. Check for revision.'],
  ['保存PASS・現在利用不可','Stored PASS; currently ineligible'],
  ['レビュー検証未完了（保存PASS・承認要件未成立）','Stored PASS; approval requirements remain unmet'],
  ['本人の試用・確認待ち','Awaiting Operator use and confirmation'],
  ['判断待ち','Awaiting Operator decision'], ['本人判断待ち','Awaiting Operator decision'],
  ['統合レビューPASS','Integrated review PASS'], ['統合レビューPASS（承認時）','Integrated review PASS at approval'],
  ['保存PASS（完了時の採用評価とは別）','Stored PASS, separate from the evaluation used for Completion'],
  ['結果受理・実装承認済み','Actual accepted and implementation approved'],
  ['結果受理・実装承認済み／現在利用不可','Actual accepted and implementation approved; currently ineligible'],
  ['未受理・未承認','Awaiting acceptance and approval'], ['承認対象なし','No approval target'],
  ['承認記録あり／現在利用不可','Approval recorded; currently ineligible'],
  ['Waiting（未提出）','Waiting for a submission'], ['Waiting（Actual待ち）','Waiting for Actual'],
  ['Waiting（B-check待ち）','Waiting for B-check'], ['Waiting（SC待ち）','Waiting for Standing Core review'],
  ['Waiting（Implementation受理）','Waiting for implementation acceptance'],
  ['前段の提出と確認を待ちます。','Wait for the preceding submission and checks.'],
  ['状態を確認できません。参照原本を確認して再取得してください。','Read the original record again to verify the state.'],
  ['この読取時点の現在性を確認。提出内容と採用基礎に一致しています。','The submission matches the adopted basis at the time of reading.'],
  ['Author：この版の所定点検と結果を確認してください。','Author: verify the required checks and results for this revision.'],
  ['Reviewer：この版の独立評価・技術判断・5 Rules・条件定義と前段所見の処置を確認してください。','Independent reviewer: assess this revision, the technical result, the five Rules, conditions, and earlier findings.'],
  ['当時の本人承認を保持しています。新規の判断資格とは区別します。','The recorded Operator approval is retained. Current eligibility for a new decision is separate.'],
  ['現在は承認要件が未成立です。提出・所定点検・独立レビューを確認後、本人が判断します。','Approval requirements are unmet. The Operator decides after the required submission and reviews.'],
  ['Author・Creator：対象版、上位basis、資料と条件を確認し、必要な改訂を一式で提出してください。','Author and creator: check the target, upstream basis, materials and conditions, then submit the necessary revision.'],
  ['本人：提示された条件を実際に使用して確認してください。その他の承認要件はnativeで再検査します。','Operator: verify the displayed conditions through actual use. Core rechecks all other requirements during confirmation.'],
  ['Reviewer・指定された確認者：記録上のPASSだけでは承認できません。条件・資料・資格・前段所見の不足を確認してください。','Reviewer and designated assessor: check missing conditions, materials, eligibility and earlier findings. Stored PASS alone does not make the proposal eligible.'],
  ['本人：実物と提出結果を確認し、結果受理・実装承認を判断してください。最終Completionは別の判断です。','Operator: review the actual result and decide whether to accept Actual and approve implementation. Completion is a separate decision.'],
  ['次担当／操作','Next owner and action'], ['現在の状態・次担当','Current status and next owner'],
  ['判断対象','Decision target'], ['現在利用可否','Current availability'], ['現在の状態','Current status'],
  ['次の担当・操作','Next owner and action'], ['案','Proposal'], ['承認済','Approved'],
  ['本文','Documents'], ['試験','Tests'], ['構造','Structure'], ['関連資料','Related material'],
  ['根拠・詳細','Grounds and details'], ['Design履歴','Design history'], ['Plan履歴','Plan history'],
  ['Implementation履歴','Implementation history'], ['履歴を取得','Load history'], ['履歴の末尾','End of history'],
  ['次の履歴を読む','Read more history'], ['全工程','All stages'], ['全Outcome','All Outcomes'],
  ['全round（取得済候補から選択）','All rounds (loaded choices)'], ['round未指定（取得済範囲）','No round (loaded scope)'],
  ['条件定義のレビュー','Condition definition review'], ['この版の判定','Verdict for this revision'],
  ['採用時の判定','Verdict at approval'], ['判断理由','Reasons for this judgment'],
  ['本人決定','Operator decision'],
  ['Panelの現在値を取得できません。','The Panel state could not be read.'],
  ['表示','View'], ['承認済の記録','Approved records'], ['あり','Present'], ['なし','None'],
  ['案の参照基礎','Proposal basis'], ['Currentの参照基礎','Current basis'], ['Current版','Current revision'],
  ['最新','Current'], ['再確認が必要','Needs verification'], ['対象なし','No target'],
  ['評価更新後／当時の周回は完了。次Outcome判断へ','Assessment updated. Prior cycle complete. Decide the next Outcome.'],
  ['Outcome案（未確定）','Outcome proposal (pending decision)'], ['Current Outcome（正式）','Current adopted Outcome'],
  ['Current Outcomeなし','No current Outcome'],
]);


const workflowKeys = new Map(Object.entries(catalog).map(([key,[ja]]) => [ja,key]));
const workflowPatterns = [
  [/^(?<status>現在の基礎と不一致・改訂確認|参照資料の状態を確認|提出の現在性を確認)。(?<reason>.+)$/, ({status,reason}) =>
    workflowText('en',status)+' / '+workflowText('en',reason)],
  [/^提案 (?<revision>r\d+)の承認記録あり／(?<state>.+)$/, ({revision,state}) =>
    'Approval recorded for proposal '+revision+' / '+workflowText('en',state)],
  [/^案 (?<revision>r\d+)$/, ({revision}) => 'Proposal '+revision],
  [/^承認済 (?<revision>r\d+)(?: ／ (?<detail>.+))?$/, ({revision,detail}) =>
    'Approved '+revision+(detail?' / '+detail:'')],
  [/^独立レビュー (?<verdict>PASS|FAIL|REVIEW_REQUIRED)$/, ({verdict}) => 'Independent review '+verdict],
  [/^済・(?<verdict>PASS|FAIL|REVIEW_REQUIRED)$/, ({verdict}) => 'Review recorded: '+verdict],
  [/^(?<verdict>PASS|FAIL|REVIEW_REQUIRED)（FIX時）$/, ({verdict}) => verdict+' at FIX'],
  [/^保存 (?<verdict>[A-Z_]+) ／ 取得不能$/, ({verdict}) => 'Saved '+verdict+' / Unavailable'],
  [/^保存時 (?<verdict>[A-Z_]+) ／ (?<state>.+)$/, ({verdict,state}) => 'Saved '+verdict+' / '+workflowText('en',state)],
  [/^Waiting（(?<stage>Actual|Implementation|B-check|SC)待ち）$/, ({stage}) => 'Waiting for '+stage],
  [/^保存された(?<stage>Plan|設計|実装結果（Actual）|成果確認)と基礎・条件を確認できます。$/, ({stage}) =>
    'You can review the saved '+workflowStage(stage)+' along with its basis and conditions.'],
  [/^Author：現在の基礎に基づく(?<stage>Plan|設計|実装結果（Actual）|成果確認)を提出してください。$/, ({stage}) =>
    'Author: submit '+workflowStage(stage)+' against the current basis.'],
  [/^Author：(?<parent>Outcomeの採用|PlanのFIX|Designの承認|Implementationの受理)を確認した後、(?<stage>Plan|設計|実装結果（Actual）|成果確認)を提出してください。$/, ({parent,stage}) =>
    'Author: after confirming '+({
      'Outcomeの採用':'Outcome adoption','PlanのFIX':'Plan FIX','Designの承認':'Design approval','Implementationの受理':'implementation acceptance'
    })[parent]+', submit '+workflowStage(stage)+'.'],
];

function workflowStage(value) {
  return ({Plan:'Plan', '設計':'Design', '実装結果（Actual）':'Actual', '成果確認':'the Completion result'})[value];
}

export function workflowText(language, source) {
  if (language !== 'en') return source;
  const known = workflowLabels.get(source);
  if (known) return known;
  const key = workflowKeys.get(source);
  if (key) return displayText(language,key);
  if (typeof source !== 'string') return source ?? '';
  for (const [pattern,render] of workflowPatterns) {
    const match = pattern.exec(source);
    if (match) return render(match.groups);
  }
  const exactVersion = [
    [/^現在利用可否：未確認$/, 'Current eligibility unverified'],
    [/^提案 (r\d+)は未承認$/, 'Proposal $1 is unapproved'],
    [/^済・提案 (r\d+)を承認$/, 'Proposal $1 approved'],
    [/^提案 (r\d+)を承認（完了時）$/, 'Proposal $1 approved at Completion'],
    [/^提案 (r\d+)を承認$/, 'Proposal $1 approved'],
    [/^済・提案 (r\d+)$/, 'Proposal $1 submitted'],
    [/^提出 (r\d+)$/, 'Submitted $1'],
    [/^承認済 (r\d+)$/, 'Approved $1'],
    [/^案 (r\d+)$/, 'Proposal $1'],
    [/^案 (r\d+)（未反映）$/, 'Proposal $1 (not adopted)'],
    [/^第(\d+)版$/, 'Revision $1'],
    [/^旧承認 (r\d+)は現在利用可。今回の案への承認ではありません。$/, 'Prior approval $1 can still be used. The current proposal is unapproved.'],
    [/^旧承認 (r\d+)は現在利用不可。今回の案への承認ではありません。$/, 'Prior approval $1 is ineligible for reuse. The current proposal is unapproved.'],
    [/^本人：固定資料と独立レビューを確認して(FIX|COMPLETE)を判断してください。$/, 'Operator: check the fixed documents and independent review, then decide $1.'],
  ];
  for (const [pattern, replacement] of exactVersion) {
    if (pattern.test(source)) return source.replace(pattern, replacement);
  }
  if (source === '本人：固定資料と独立レビューを確認して設計承認を判断してください。') {
    return 'Operator: check the fixed documents and independent review, then decide whether to approve the Design.';
  }
  if (source.includes('。') && source.includes(' 旧承認 ')) {
    return source.split(' 旧承認 ').map((text,index) => workflowText(language,index?'旧承認 '+text:text)).join(' ');
  }
  if (source.includes(' ／ ')) {
    return source.split(' ／ ').map(text => workflowText(language,text)).join(' / ');
  }
  return /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u.test(source)
    ? displayText(language, 'unknownReason') : source;
}

export function workflowLabel(node, source) {
  return localize(node, language => workflowText(language, source));
}
