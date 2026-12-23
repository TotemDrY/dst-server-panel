"""运维记录查询。"""
from fastapi import APIRouter, Depends, Query

from .. import audit, deps

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
def list_audit(limit: int = Query(100, ge=1, le=500),
               user=Depends(deps.require_permission("users.manage"))):
    return {"entries": audit.recent(limit)}
