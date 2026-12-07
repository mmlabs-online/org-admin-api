from fastapi import APIRouter

from app.modules.app_credentials.introspect_router import (
    router as app_credentials_introspect_router,
)
from app.modules.auth.router import router as auth_router
from app.modules.bug_reports.auth_router import router as bug_report_auth_router
from app.modules.bug_reports.router import router as bug_report_router
from app.modules.deployer_credentials.router import router as deployer_credentials_router
from app.modules.entitlements.router import router as entitlements_router
from app.modules.invitations.router import router as invitations_router
from app.modules.organizations.app_router import router as org_app_router
from app.modules.organizations.auth_router import router as org_auth_router
from app.modules.organizations.router import router as organizations_router
from app.modules.rbac.catalog_router import router as catalog_router
from app.modules.releases.app_router import router as releases_app_router
from app.modules.releases.deployment_router import router as releases_deployment_router
from app.modules.releases.router import router as releases_router
from app.modules.stats.router import router as stats_router
from app.modules.usage.app_router import router as usage_app_router
from app.modules.usage.router import router as usage_metrics_router
from app.modules.usage.staff_read_router import router as staff_usage_read_router
from app.modules.users.auth_router import router as users_auth_router

api_router = APIRouter()
api_router.include_router(organizations_router)
api_router.include_router(entitlements_router)
api_router.include_router(stats_router)
api_router.include_router(deployer_credentials_router)
api_router.include_router(auth_router)
api_router.include_router(org_auth_router)
api_router.include_router(bug_report_auth_router)
api_router.include_router(users_auth_router)
api_router.include_router(bug_report_router)
api_router.include_router(invitations_router)
api_router.include_router(releases_router)
api_router.include_router(releases_app_router)
api_router.include_router(org_app_router)
api_router.include_router(releases_deployment_router)
api_router.include_router(usage_metrics_router)
api_router.include_router(usage_app_router)
api_router.include_router(app_credentials_introspect_router)
api_router.include_router(staff_usage_read_router)
# Public (D17), always mounted; the staff RBAC router is gated in `create_app`.
api_router.include_router(catalog_router)
