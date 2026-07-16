"""Entry point: uv run python -m services.tg_bot"""

import asyncio
import logging
import sys

from services.kb.factory import build_search_service

from .bot import BotApp
from .config import get_settings
from services.common.llm import LLMSettings, build_llm
from .rag import RagAnswerer


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = get_settings()
    llm_settings = LLMSettings()
    if not settings.tg_bot_token:
        sys.exit("TG_BOT_TOKEN не задан в .env")
    if llm_settings.llm_provider.lower() == "openai" and not llm_settings.openai_api_key:
        sys.exit("OPENAI_API_KEY не задан в .env (или установите LLM_PROVIDER=ollama)")

    kb_settings, store, search = build_search_service()
    # Fail fast с понятной ошибкой, если Ollama не запущена или модель не скачана.
    search.embedder.ensure_ready()

    llm = build_llm(llm_settings)
    logging.getLogger(__name__).info("LLM-провайдер: %s", llm.name)
    answerer = RagAnswerer(search, llm, top_k=settings.rag_top_k)

    def analyzer(symbol: str) -> tuple[str, str | None]:
        from services.analysis.chart import render_chart
        from services.analysis.engine import AnalysisEngine, format_report
        from services.md.client import MT5Client
        from services.md.config import get_settings as md_settings

        with MT5Client(md_settings().terminal_path) as client:
            snapshot = client.snapshot(symbol)
        engine = AnalysisEngine(
            search, llm, log_dir=kb_settings.data_dir / "analysis-log"
        )
        report = engine.analyze(symbol, snapshot)
        chart_path: str | None = None
        try:
            chart_path = str(
                render_chart(
                    report.symbol, "H1", snapshot["candles"]["H1"],
                    report.features.levels, report.price,
                    kb_settings.data_dir / "charts",
                )
            )
        except Exception:  # график — бонус, его сбой не должен ломать анализ
            logging.getLogger(__name__).exception("chart render failed")
        return format_report(report), chart_path

    def journal(days: int) -> str:
        from services.journal.stats import compute_stats, format_stats
        from services.journal.trades import build_trades
        from services.md.client import MT5Client
        from services.md.config import get_settings as md_settings

        with MT5Client(md_settings().terminal_path) as client:
            trades = build_trades(client.deals(days))
        return format_stats(compute_stats(trades), days)

    from services.common.stt import Transcriber
    from services.control.adapters.mt5_drawing_adapter import MT5DrawingAdapter
    from services.control.operator import ControlOperator
    from services.control.safety import ControlPolicy

    operator = ControlOperator(
        MT5DrawingAdapter(),
        ControlPolicy(),  # prop_account_mode=True по умолчанию — сделки заблокированы
        log_dir=kb_settings.data_dir / "control-log",
    )

    app = BotApp(
        settings, answerer, store,
        analyzer=analyzer,
        journal=journal,
        transcriber=Transcriber("small"),  # грузится лениво при первом голосовом
        voice_dir=kb_settings.data_dir / "voice",
        operator=operator,
    )
    asyncio.run(app.run())


if __name__ == "__main__":
    main()
