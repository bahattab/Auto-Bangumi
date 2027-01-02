from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from module.database import Database, get_db
from module.downloader import DownloadClient, DownloaderPool, resolve_downloader_id
from module.manager import SeasonCollector
from module.models import APIResponse, Bangumi, Movie, RSSItem, RSSUpdate, Torrent
from module.rss import RSSAnalyser, RSSEngine
from module.searcher import available_sites
from module.security.api import get_current_user

from .response import u_response

router = APIRouter(
    prefix="/rss", tags=["rss"], dependencies=[Depends(get_current_user)]
)


# Valid values of RSSItem.parser (same as the options in webui ab-add-rss);
# these are not mapped as site names even when a search site shares the name (mikan)
PARSER_TYPES = {"mikan", "tmdb", "parser"}


@router.get(path="", response_model=list[RSSItem])
async def get_rss(db: Database = Depends(get_db)):
    return await db.rss.search_all()


@router.post(path="/add", response_model=APIResponse)
async def add_rss(rss: RSSItem, db: Database = Depends(get_db)):
    engine = RSSEngine(db)
    result = await engine.add_rss(
        rss.url, rss.name, rss.aggregate, rss.parser, rss.downloader_id
    )
    return u_response(result)


@router.post(
    path="/enable/many",
    response_model=APIResponse,
)
async def enable_many_rss(
    rss_ids: list[int],
    db: Database = Depends(get_db),
):
    engine = RSSEngine(db)
    result = await engine.enable_list(rss_ids)
    return u_response(result)


@router.delete(
    path="/delete/{rss_id}",
    response_model=APIResponse,
)
async def delete_rss(rss_id: int, db: Database = Depends(get_db)):
    if await db.rss.delete(rss_id):
        return JSONResponse(
            status_code=200,
            content={"msg_en": "Delete RSS successfully.", "msg_zh": "删除 RSS 成功。"},
        )
    else:
        return JSONResponse(
            status_code=400,
            content={"msg_en": "Delete RSS failed.", "msg_zh": "删除 RSS 失败。"},
        )


@router.post(
    path="/delete/many",
    response_model=APIResponse,
)
async def delete_many_rss(
    rss_ids: list[int],
    db: Database = Depends(get_db),
):
    engine = RSSEngine(db)
    result = await engine.delete_list(rss_ids)
    return u_response(result)


@router.patch(
    path="/disable/{rss_id}",
    response_model=APIResponse,
)
async def disable_rss(rss_id: int, db: Database = Depends(get_db)):
    if await db.rss.disable(rss_id):
        return JSONResponse(
            status_code=200,
            content={
                "msg_en": "Disable RSS successfully.",
                "msg_zh": "禁用 RSS 成功。",
            },
        )
    else:
        return JSONResponse(
            status_code=404,
            content={"msg_en": "Disable RSS failed.", "msg_zh": "禁用 RSS 失败。"},
        )


@router.post(
    path="/disable/many",
    response_model=APIResponse,
)
async def disable_many_rss(rss_ids: list[int], db: Database = Depends(get_db)):
    engine = RSSEngine(db)
    result = await engine.disable_list(rss_ids)
    return u_response(result)


@router.patch(
    path="/update/{rss_id}",
    response_model=APIResponse,
)
async def update_rss(
    rss_id: int,
    data: RSSUpdate,
    db: Database = Depends(get_db),
):
    if await db.rss.update(rss_id, data):
        return JSONResponse(
            status_code=200,
            content={"msg_en": "Update RSS successfully.", "msg_zh": "更新 RSS 成功。"},
        )
    else:
        return JSONResponse(
            status_code=404,
            content={"msg_en": "Update RSS failed.", "msg_zh": "更新 RSS 失败。"},
        )


@router.post(
    path="/refresh/all",
    response_model=APIResponse,
)
async def refresh_all(db: Database = Depends(get_db)):
    async with DownloaderPool() as downloaders:
        engine = RSSEngine(db)
        await engine.refresh_rss(downloaders, analyser=RSSAnalyser())
    return JSONResponse(
        status_code=200,
        content={
            "msg_en": "Refresh all RSS successfully.",
            "msg_zh": "刷新 RSS 成功。",
        },
    )


@router.post(
    path="/refresh/{rss_id}",
    response_model=APIResponse,
)
async def refresh_rss(rss_id: int, db: Database = Depends(get_db)):
    async with DownloaderPool() as downloaders:
        engine = RSSEngine(db)
        await engine.refresh_rss(downloaders, rss_id, RSSAnalyser())
    return JSONResponse(
        status_code=200,
        content={"msg_en": "Refresh RSS successfully.", "msg_zh": "刷新 RSS 成功。"},
    )


@router.get(
    path="/torrent/{rss_id}",
    response_model=list[Torrent],
)
async def get_torrent(
    rss_id: int,
    db: Database = Depends(get_db),
):
    engine = RSSEngine(db)
    return await engine.get_rss_torrents(rss_id)


# Old API
analyser = RSSAnalyser()


@router.post(
    "/analysis",
    response_model=Bangumi | Movie,
)
async def analysis(rss: RSSItem):
    data = await analyser.link_to_data(rss)
    if isinstance(data, (Bangumi, Movie)):
        return data
    return u_response(data)


@router.post("/collect", response_model=APIResponse)
async def download_collection(data: Bangumi):
    async with DownloadClient(resolve_downloader_id(data.downloader_id)) as client:
        collector = SeasonCollector(client)
        resp = await collector.collect_season(data, data.rss_link)
        return u_response(resp)


@router.post("/subscribe", response_model=APIResponse)
async def subscribe(data: Bangumi, rss: RSSItem):
    # When subscribing from search the frontend sends the site name (nyaa/dmhy), but
    # the analyser only knows parser types mikan/tmdb (see rss/analyser.py); a site
    # name would silently skip TMDB completion (#1053). Map the site name to a parser
    # here using the search source config; values that are already parser types pass
    # through unchanged and take no part in site mapping, so that parsers sharing a
    # site's name, such as "mikan", are not rewritten by config.
    parser = rss.parser
    if parser not in PARSER_TYPES:
        providers = available_sites()
        if parser in providers:
            parser = providers[parser]["parser"]
    resp = await SeasonCollector.subscribe_season(data, parser=parser)
    return u_response(resp)
