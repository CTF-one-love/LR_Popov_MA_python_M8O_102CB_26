from typing import Any

import pytest


@pytest.fixture
def raw() -> dict[str, Any]:
    return {
        "submission_id": "demo-001",
        "student_id": "student-demo",
        "assignment_id": "lab-1",
        "timestamp": "2026-01-01T09:00:00Z",
        "text": "Учебный пример.\n",
        "code": "print('demo')\n",
        "ai_declaration": {"used": False, "details": ""},
    }
