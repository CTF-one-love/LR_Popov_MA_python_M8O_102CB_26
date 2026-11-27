"""Сборка зависимостей приложения и подключение анализаторов."""

from lab1.analysis import AnalyzerRegistry
from lab1.analyzers.ai_declaration import AIDeclarationAnalyzer
from lab1.analyzers.length import LengthAnalyzer
from lab1.analyzers.template import TemplateAnalyzer


def build_registry() -> AnalyzerRegistry:
    """Зарегистрировать два основных анализатора и расширение для защиты."""
    registry = AnalyzerRegistry()
    registry.register("length", LengthAnalyzer)
    registry.register("template", TemplateAnalyzer)
    registry.register("ai-declaration", AIDeclarationAnalyzer)
    return registry
