# Capture ↔ library case map

## From repo `processed_pcap_files/`

| Capture file | Library case id | Source |
|---|---|---|
| `tc-03-e2e-registration-update.json` | `tc-03-e2e-registration-update` | `registration_update_without_follow_on_request.json` |
| `tc-05-gnb-du-initiated-ue-context-release.json` | `tc-05-gnb-du-initiated-ue-context-release` | `gnb_du_initiated_ue_context_release.json` |
| `tc-06-f1-setup-for-nr.json` | `tc-06-f1-setup-for-nr` | `f1_setup.json` |
| `tc-07-ue-initial-access.json` | `tc-07-ue-initial-access` | `initial_ue_access_ue_context_creation.json` |
| `tc-09-rrc-connected-to-rrc-inactive.json` | `tc-09-rrc-connected-to-rrc-inactive` | `rrc_connected_inactive.json` |
| `tc-11-ue-attach-over-e1-f1.json` | `tc-11-ue-attach-over-e1-f1` | `ue_attach_over_e1_f1.json` |
| `ue-initiated-detach-eutran.json` | `ue-initiated-detach-eutran` | `ue_bearer_release.json` |
| `failed-ue-attach.json` | _(negative / debug)_ | `failed_ue_attach.json` |

## From AI5GTest-Demo (Project store staging)

Val-ready protocol JSON only (listed by `/api/sut/captures`):

| Capture file | Notes |
|---|---|
| `demo-tc-05-gnb-du-initiated-ue-context-release.json` | Demo raw PCAP JSON for TC-05 |
| `demo-sample-logs-tc05.json` | Small 8-window demo sample for TC-05 |
| `demo-tc-11-ue-attach-over-e1-f1-from-results.json` | Protocol windows extracted from `results_UE-attach over e1-f1.json` |
| `demo-final-extracted-windows.json` | Protocol windows extracted from `final.json` |

Not Val protocol logs (kept under `../demo/` or `../demo-gen/`):

- Gen drafts: `F1_Setup_for_NR.json`, `Initial_UE_Access.json`, `Inter_gNB_DU_Mobility_for_5G_NSA_and_SA.json`, `UE_Initiated_Detach_Procedure_for_E_UTRAN.json`
- Val result traces: `final.json`, `results_updated.json`, `results_UE-attach over e1-f1.json`
- Bundle: `AI5GTest-Demo.zip`
