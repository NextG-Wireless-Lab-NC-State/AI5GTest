# Capture ↔ library case map

| Capture file | Library case id | Source under `processed_pcap_files/` |
|---|---|---|
| `tc-03-e2e-registration-update.json` | `tc-03-e2e-registration-update` | `registration_update_without_follow_on_request.json` |
| `tc-05-gnb-du-initiated-ue-context-release.json` | `tc-05-gnb-du-initiated-ue-context-release` | `gnb_du_initiated_ue_context_release.json` |
| `tc-06-f1-setup-for-nr.json` | `tc-06-f1-setup-for-nr` | `f1_setup.json` |
| `tc-07-ue-initial-access.json` | `tc-07-ue-initial-access` | `initial_ue_access_ue_context_creation.json` |
| `tc-09-rrc-connected-to-rrc-inactive.json` | `tc-09-rrc-connected-to-rrc-inactive` | `rrc_connected_inactive.json` |
| `tc-11-ue-attach-over-e1-f1.json` | `tc-11-ue-attach-over-e1-f1` | `ue_attach_over_e1_f1.json` |
| `ue-initiated-detach-eutran.json` | `ue-initiated-detach-eutran` | `ue_bearer_release.json` |
| `failed-ue-attach.json` | _(negative / debug)_ | `failed_ue_attach.json` |

`inter-gnb-du-mobility` has no dedicated dump in the sample set yet — use Agent Gen or attach your own capture.
