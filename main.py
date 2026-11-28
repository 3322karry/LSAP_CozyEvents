"""LSAP_CozyEvents — AstrBot 插件入口。

当前只包含骨架与自检指令，业务功能等待需求录入。
"""

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

PLUGIN_ID = "astrbot_plugin_lsap_cozyevents"
PLUGIN_VERSION = "0.1.0"


class CozyEventsPlugin(Star):
    """LSAP 系列的活动与事件插件。"""

    def __init__(self, context: Context) -> None:
        super().__init__(context)

    async def initialize(self) -> None:
        """插件实例化后记录初始化状态。"""
        logger.info("%s v%s initialized.", PLUGIN_ID, PLUGIN_VERSION)

    @filter.command("cozyevents", alias={"cozy"})
    async def cozyevents(self, event: AstrMessageEvent):
        """查看插件骨架状态。"""
        yield event.plain_result(
            f"LSAP_CozyEvents v{PLUGIN_VERSION} 骨架已加载。\n"
            "业务功能尚未实现，等待需求录入。"
        )

    async def terminate(self) -> None:
        """插件卸载或停用时清理资源。"""
        logger.info("%s terminated.", PLUGIN_ID)
