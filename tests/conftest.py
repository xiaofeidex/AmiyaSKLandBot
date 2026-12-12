"""No driver startup, external APIs, QQ connections or production database."""

import nonebot
from nonebot.adapters.onebot.v11 import Adapter

nonebot.init(driver="~fastapi", log_level="WARNING", skland={"ricc_enabled": True})
nonebot.get_driver().register_adapter(Adapter)
assert nonebot.load_plugin("nonebot_plugin_skland")
