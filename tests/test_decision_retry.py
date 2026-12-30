"""If building the file fails after approval, approving again must finish the job."""
import asyncio

import pytest
from fastapi import HTTPException


def test_approve_again_after_a_failed_export(app):
    async def scenario():
        rule = await app.chat("show it")
        app.fail_export = True
        with pytest.raises(HTTPException) as failed:
            await app.decide(rule)
        assert failed.value.status_code == 503 and app.pool.audits == []
        with pytest.raises(HTTPException) as too_late:
            await app.decide(rule, approved=False)
        assert too_late.value.status_code == 409
        done = await app.decide(rule)
        assert done["status"] == "approved" and len(done["file"]) == 1 and len(app.pool.audits) == 1

    asyncio.run(scenario())
