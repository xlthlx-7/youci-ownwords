"""Built frontend assets and SPA fallback; register after API routers."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, FileResponse
from ownwords.config import ROOT
from ownwords.services import problem

router = APIRouter()

@router.get('/{path:path}', include_in_schema=False)
def frontend(path: str, request: Request):
    if path.startswith(('api/', 'health/')):
        problem(404, 'NOT_FOUND', '接口不存在')
    dist = getattr(request.app.state, 'web_dist', ROOT / 'apps/web/dist')
    target = (dist / path).resolve()
    if target.is_relative_to(dist.resolve()) and target.is_file():
        return FileResponse(target)
    if (dist / 'index.html').exists(): return FileResponse(dist / 'index.html')
    return JSONResponse({'detail': {'code': 'FRONTEND_NOT_BUILT', 'message': '请运行 npm run dev，或先 npm run build'}}, status_code=404)

