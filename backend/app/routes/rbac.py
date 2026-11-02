from fastapi import APIRouter, Depends

from app.dependencies.auth import require_roles
from app.models import User


router = APIRouter(prefix = "/api/rbac", tags = ["role-based access"])


@router.get("/employee")
def employee_resource(
    user: User = Depends(require_roles("employee", "hr", "admin")),
):
    return {"message": "Employee resource", "user_id": str(user.id)}


@router.get("/hr")
def hr_resource(user: User = Depends(require_roles("hr", "admin"))):
    return {"message": "HR resource", "user_id": str(user.id)}


@router.get("/admin")
def admin_resource(user: User = Depends(require_roles("admin"))):
    return {"message": "Admin resource", "user_id": str(user.id)}
