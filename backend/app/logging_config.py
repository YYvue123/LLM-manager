"""日志配置 - 控制台输出详细日志"""
import logging
import sys


def setup_logging(level: str = "DEBUG") -> None:
    """配置根日志：控制台输出，详细格式"""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.DEBUG))

    # 避免重复添加 handler
    if root.handlers:
        return

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.DEBUG)

    fmt = (
        "%(asctime)s | %(levelname)-8s | %(name)s:%(funcName)s:%(lineno)d | %(message)s"
    )
    formatter = logging.Formatter(
        fmt,
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console.setFormatter(formatter)
    root.addHandler(console)

    # 降低第三方库噪音
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.error").setLevel(logging.INFO)
    logging.getLogger("sqlalchemy").setLevel(logging.WARNING)
