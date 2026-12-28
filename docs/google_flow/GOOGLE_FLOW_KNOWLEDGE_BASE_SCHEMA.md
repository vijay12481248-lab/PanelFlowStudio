# Google Flow Knowledge Base Schema

**File:** `%LOCALAPPDATA%\PanelFlow Studio\flow_knowledge_base.json` (override via `PANELFLOW_APP_DATA`)  
**Implementation:** `engine/browser_bridge/flow_knowledge.py`  
**Schema Version:** `1` (atomic `.tmp` + `os.replace()` writes)

## Top-Level Structure
```json
{
  "schema_version": 1,
  "updated_at": "ISO-8601 UTC",
  "observations": [
    {
      "id": "obs_xxxxxxxxxx",
      "category": "model_capability | feature_registry | ui_navigation_map | interaction_recipe | image_workflow | image_editing_workflow | video_workflow | prompt_template | account_availability | known_limitation | error_pattern | recovery_procedure | generation_example_pass | generation_example_fail | ui_change_history | regression_test | product_documentation",
      "feature_name": "string",
      "source": "string",
      "discovery_date": "ISO-8601 UTC",
      "account_context": "string",
      "workflow": "string",
      "verification_status": "documented | verified_live | assumed | deprecated",
      "confidence": 0.0,
      "summary": "string",
      "ui_evidence": {},
      "limitations": "string"
    }
  ],
  "recipes": {
    "<recipe_id>": {
      "id": "string",
      "version": 1,
      "updated_at": "ISO-8601 UTC",
      "verification_status": "documented | verified_live | assumed | deprecated",
      "preconditions": [],
      "steps": [],
      "postconditions": [],
      "fallback": "string",
      "history": []
    }
  },
  "ui_snapshots": [],
  "ui_change_history": [],
  "accounts": {
    "<profile_id>": {
      "profile_id": "string",
      "updated_at": "ISO-8601 UTC"
    }
  },
  "regression_tests": []
}
```
Secrets (`password`, `cookie`, `token`, `secret`, `auth_header`, `session_key`) are stripped before write.
