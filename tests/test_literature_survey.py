"""Tests for taxonomy-driven literature survey generation."""

import json
from pathlib import Path

import pytest
import yaml

from scripts.llm_cache import LLMCallResult
from scripts.openai_responses import ResponseGenerationError
from scripts.literature_survey import (
    SurveySynthesisError,
    _llm_topic_synthesis,
    _validate_topic_synthesis_response,
    build_literature_surveys,
    process_survey_jobs,
)


def test_validate_topic_synthesis_response_rejects_empty_text():
    with pytest.raises(SurveySynthesisError) as exc_info:
        _validate_topic_synthesis_response("")

    assert exc_info.value.category == "empty_response"


def test_validate_topic_synthesis_response_rejects_malformed_json():
    with pytest.raises(SurveySynthesisError) as exc_info:
        _validate_topic_synthesis_response("not-json")

    assert exc_info.value.category == "invalid_json"


def test_validate_topic_synthesis_response_rejects_invalid_english_outline():
    raw = """{
      "outline": ["wrong", "wrong", "wrong", "wrong", "wrong"],
      "outline_zh": [
        "主流方向：x", "研究共性：x", "关键差异：x", "趋势演进：x", "开放问题：x"
      ]
    }"""

    with pytest.raises(SurveySynthesisError) as exc_info:
        _validate_topic_synthesis_response(raw)

    assert exc_info.value.category == "invalid_outline"


def _valid_topic_synthesis_response() -> str:
    return """{
      "outline": [
        "Mainstream direction: x", "Shared research pattern: x", "Key differences: x",
        "Trend evolution: x", "Open questions: x"
      ],
      "outline_zh": [
        "主流方向：x", "研究共性：x", "关键差异：x", "趋势演进：x", "开放问题：x"
      ]
    }"""


def test_topic_synthesis_retries_invalid_json_then_succeeds(tmp_path, monkeypatch):
    responses = iter(["not-json", _valid_topic_synthesis_response()])
    calls = []

    def fake_llm_chat(*args, **kwargs):
        calls.append((args, kwargs))
        return next(responses)

    monkeypatch.setenv("HUB_LLM_CACHE_DB", str(tmp_path / "llm-cache.db"))
    monkeypatch.setattr("scripts.generate_interpretations._llm_chat", fake_llm_chat)

    result = _llm_topic_synthesis({"id": "method"}, [], [])

    assert result["outline"][0] == "Mainstream direction: x"
    assert len(calls) == 2
    assert "invalid_json" in calls[1][0][0][0]["content"]
    assert calls[1][1]["max_tokens"] > calls[0][1]["max_tokens"]


@pytest.mark.parametrize("wrapper", [
    "```json\n%s\n```",
    "Note {placeholder}:\n%s\nFinished {complete}.",
    '```json\n%s\n```\nSchema example: {"other": true}',
])
def test_survey_accepts_complete_json_with_benign_wrappers(wrapper):
    result = _validate_topic_synthesis_response(wrapper % _valid_topic_synthesis_response())
    assert len(result["outline"]) == 5


def test_survey_decoder_handles_braces_and_escaped_quotes_in_text():
    payload = json.loads(_valid_topic_synthesis_response())
    payload["outline"][0] = 'Mainstream direction: using {state} and "actions"'
    assert _validate_topic_synthesis_response(json.dumps(payload))["outline"][0] == payload["outline"][0]


def test_survey_rejects_truncated_outer_object_instead_of_salvaging_nested_json():
    raw = '{"nested": ' + _valid_topic_synthesis_response()
    with pytest.raises(SurveySynthesisError, match="line .*column") as error:
        _validate_topic_synthesis_response(raw)
    assert error.value.category == "invalid_json"


def test_survey_rejects_ambiguous_complete_responses():
    raw = _valid_topic_synthesis_response() + "\n" + _valid_topic_synthesis_response()
    with pytest.raises(SurveySynthesisError, match="ambiguous"):
        _validate_topic_synthesis_response(raw)


@pytest.mark.parametrize("reason", ["max_output_tokens", "length"])
def test_survey_recovers_from_token_truncation_without_caching_partial_text(tmp_path, monkeypatch, reason):
    import requests
    from scripts import generate_interpretations as gi
    from scripts import literature_survey as survey
    from scripts.llm_cache import get_default_cache

    calls = []
    def post(url, **kwargs):
        calls.append(kwargs["json"])
        payload = {
            "status": "incomplete" if len(calls) == 1 else "completed",
            "incomplete_details": {"reason": reason} if len(calls) == 1 else None,
            "usage": {"output_tokens": kwargs["json"]["max_output_tokens"]},
            "output": [{"type": "message", "content": [{
                "type": "output_text", "text": '{"outline": [' if len(calls) == 1 else _valid_topic_synthesis_response(),
            }]}],
        }
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(payload).encode()
        return response

    monkeypatch.setenv("HUB_LLM_CACHE_DB", str(tmp_path / "llm-cache.db"))
    monkeypatch.setattr(gi, "API_KEY", "test-key")
    monkeypatch.setattr(survey, "SURVEY_LLM_MAX_TOKENS", 8192)
    monkeypatch.setattr(survey, "SURVEY_LLM_RETRY_MAX_TOKENS", 16384)
    monkeypatch.setattr("scripts.openai_responses.requests.post", post)
    result = _llm_topic_synthesis({"id": "survey"}, [], [])
    assert len(result["outline"]) == 5
    assert [request["max_output_tokens"] for request in calls] == [8192, 16384]
    assert all(request["text"]["format"]["type"] == "json_object" for request in calls)
    rows = get_default_cache()._get_conn().execute("SELECT response_text FROM llm_cache").fetchall()
    assert len(rows) == 1
    assert rows[0]["response_text"] == _valid_topic_synthesis_response()


@pytest.mark.parametrize("reason", ["max_output_tokens", "length"])
def test_persistent_truncation_still_fails_with_bounded_token_budget(tmp_path, monkeypatch, reason):
    from scripts import literature_survey as survey
    budgets = []
    def fail(*args, **kwargs):
        budgets.append(kwargs["max_tokens"])
        raise ResponseGenerationError("incomplete", reason, max_tokens=kwargs["max_tokens"])
    monkeypatch.setenv("HUB_LLM_CACHE_DB", str(tmp_path / "llm-cache.db"))
    monkeypatch.setattr(survey, "SURVEY_LLM_MAX_TOKENS", 8192)
    monkeypatch.setattr(survey, "SURVEY_LLM_RETRY_MAX_TOKENS", 16384)
    monkeypatch.setattr("scripts.generate_interpretations._llm_chat", fail)
    with pytest.raises(SurveySynthesisError, match="attempts=3/3") as error:
        _llm_topic_synthesis({"id": "survey"}, [], [])
    assert error.value.category == "incomplete_response"
    assert budgets == [8192, 16384, 16384]


def test_topic_synthesis_retries_three_times_then_raises(tmp_path, monkeypatch):
    calls = []

    def fake_llm_chat(*args, **kwargs):
        calls.append((args, kwargs))
        return "not-json"

    monkeypatch.setenv("HUB_LLM_CACHE_DB", str(tmp_path / "llm-cache.db"))
    monkeypatch.setattr("scripts.generate_interpretations._llm_chat", fake_llm_chat)

    with pytest.raises(SurveySynthesisError) as exc_info:
        _llm_topic_synthesis({"id": "method"}, [], [])

    message = str(exc_info.value)
    assert exc_info.value.category == "invalid_json"
    assert "topic=method" in message
    assert "attempts=3/3" in message
    assert "category=invalid_json" in message
    assert len(calls) == 3


def test_topic_synthesis_evicts_invalid_cached_response_before_retry(tmp_path, monkeypatch):
    responses = iter(
        [
            LLMCallResult.from_text("not-json"),
            LLMCallResult.from_text(_valid_topic_synthesis_response()),
        ]
    )
    calls = []

    def fake_llm_call_once(*args, **kwargs):
        calls.append((args, kwargs))
        return next(responses)

    monkeypatch.setenv("HUB_LLM_CACHE_DB", str(tmp_path / "llm-cache.db"))
    monkeypatch.setattr("scripts.generate_interpretations.API_KEY", "test-key")
    monkeypatch.setattr("scripts.generate_interpretations._llm_call_once", fake_llm_call_once)

    result = _llm_topic_synthesis({"id": "method"}, [], [])

    assert result["outline"][0] == "Mainstream direction: x"
    assert len(calls) == 2


def test_build_literature_surveys_groups_taxonomy_and_score_components(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    data_dir.joinpath("papers.yaml").write_text(
        yaml.dump(
            [
                {
                    "id": "method-1",
                    "title": "A Strong World Model Method",
                    "year": 2026,
                    "paper_type": ["method"],
                    "tags": ["world model", "video"],
                    "analysis": {
                        "innovations": ["Introduces trace-conditioned world modeling for robot policies"],
                        "methodology": "Uses trace prediction as a compact representation for planning.",
                        "key_results": "Improves trajectory prediction over video-token baselines.",
                        "limitations": ["Depends on reliable trace extraction"],
                    },
                    "analysis_cn": {
                        "innovations": ["提出用于机器人策略的轨迹条件世界建模"],
                        "methodology": "使用轨迹预测作为规划的紧凑表示。",
                        "key_results": "相比视频 token 基线提升了轨迹预测效果。",
                        "limitations": ["依赖可靠的轨迹提取"],
                    },
                    "score": {
                        "read_first_score": 91,
                        "components": {
                            "topical_relevance": {"value": 95},
                            "reproducibility": {"value": 70},
                        },
                    },
                },
                {
                    "id": "benchmark-1",
                    "title": "WorldBench",
                    "year": 2025,
                    "paper_type": ["benchmark"],
                    "tags": ["benchmark", "dataset"],
                    "score": {
                        "read_first_score": 83,
                        "components": {
                            "topical_relevance": {"value": 88},
                            "reproducibility": {"value": 90},
                        },
                    },
                },
                {
                    "id": "method-2",
                    "title": "A Lower Ranked Method",
                    "year": 2024,
                    "paper_type": ["method"],
                    "tags": ["world model"],
                    "analysis": {
                        "innovations": ["Adds latent dynamics ablations for planning"],
                        "methodology": "Compares latent dynamics variants under the same planner.",
                        "key_results": "Shows planning quality is sensitive to dynamics representation.",
                        "limitations": ["Small benchmark coverage"],
                    },
                    "score": {"read_first_score": 55},
                },
            ],
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    count = build_literature_surveys(
        data_dir,
        {
            "research": {
                "taxonomy": {
                    "paper_types": [
                        {"label": "method", "description": "New methods and algorithms"},
                        {"label": "benchmark", "description": "Datasets and evaluation protocols"},
                    ]
                }
            }
        },
        generated_at="2026-06-26T00:00:00Z",
        use_llm=False,
    )

    surveys = yaml.safe_load((data_dir / "surveys.yaml").read_text(encoding="utf-8"))

    assert count == 2
    assert surveys["schema_version"] == "awesome-hub.surveys.v1"
    assert [topic["id"] for topic in surveys["topics"]] == ["method", "benchmark"]
    assert surveys["topics"][0]["paper_count"] == 2
    assert surveys["topics"][0]["top_papers"][0]["id"] == "method-1"
    assert surveys["topics"][0]["component_averages"]["topical_relevance"] == 95
    review = surveys["topics"][0]["literature_review"]
    review_zh = surveys["topics"][0]["literature_review_zh"]
    assert review["scope_methodology"]
    assert review["line_of_work_matrix"]
    assert review["consensus"]
    assert review["disagreements"]
    assert surveys["topics"][0]["literature_review"]["timeline"]
    assert surveys["topics"][0]["literature_review"]["references"][0]["id"] == "method-1"
    assert review_zh["研究路线矩阵"]
    assert review_zh["共识"]
    assert "trace prediction" not in " ".join(review["consensus"])
    assert "world model, video" not in " ".join(review["disagreements"])
    assert any(item["路线"] == "方法表示与目标设计" for item in review_zh["研究路线矩阵"])
    assert surveys["topics"][0]["related_work_outline"][0].startswith("Mainstream direction:")
    assert "trace-conditioned world modeling" in surveys["topics"][0]["related_work_outline"][0]
    assert surveys["topics"][0]["related_work_outline"][1].startswith("Shared research pattern:")
    assert "Improves trajectory prediction" in surveys["topics"][0]["related_work_outline"][1]
    assert surveys["topics"][0]["related_work_outline"][2].startswith("Key differences:")
    assert surveys["topics"][0]["related_work_outline"][3].startswith("Trend evolution:")
    assert surveys["topics"][0]["related_work_outline"][4].startswith("Open questions:")
    assert "Depends on reliable trace extraction" in surveys["topics"][0]["related_work_outline"][4]
    assert surveys["topics"][0]["label_zh"] == "方法"
    assert "新方法和算法" in surveys["topics"][0]["description_zh"]
    assert surveys["topics"][0]["related_work_outline_zh"][0].startswith("主流方向：")
    assert "轨迹条件世界建模" in surveys["topics"][0]["related_work_outline_zh"][0]
    assert surveys["topics"][0]["related_work_outline_zh"][1].startswith("研究共性：")
    assert "相比视频 token 基线提升了轨迹预测效果" in surveys["topics"][0]["related_work_outline_zh"][1]
    assert surveys["topics"][0]["synthesis_status"] == "fallback"
    assert "warning_survey_synthesis_fallback" in surveys["topics"][0]["generation_notes"]
    assert surveys["topics"][1]["top_tags"] == ["benchmark", "dataset"]
    assert surveys["topics"][1]["label_zh"] == "基准"


def test_build_literature_surveys_can_enqueue_llm_jobs_without_calling_llm(tmp_path: Path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    data_dir.joinpath("papers.yaml").write_text(
        yaml.dump(
            [
                {
                    "id": "method-1",
                    "title": "A Strong World Model Method",
                    "abstract": "World model method.",
                    "paper_type": ["method"],
                    "tags": ["world model"],
                }
            ],
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    def fail_if_called(*args, **kwargs):
        raise AssertionError("build should enqueue survey LLM work, not call it")

    monkeypatch.setattr("scripts.literature_survey._llm_topic_synthesis", fail_if_called)

    count = build_literature_surveys(
        data_dir,
        {"research": {"taxonomy": {"paper_types": [{"label": "method", "description": "Methods"}]}}},
        generated_at="2026-06-26T00:00:00Z",
        use_llm=False,
        enqueue_llm=True,
    )

    surveys = yaml.safe_load((data_dir / "surveys.yaml").read_text(encoding="utf-8"))
    jobs = yaml.safe_load((data_dir / "survey_jobs.yaml").read_text(encoding="utf-8"))

    assert count == 1
    assert surveys["topics"][0]["id"] == "method"
    assert surveys["topics"][0]["related_work_outline"]
    assert jobs["schema_version"] == "awesome-hub.survey-jobs.v1"
    assert jobs["jobs"][0]["status"] == "pending"
    assert jobs["jobs"][0]["topic_id"] == "method"
    assert jobs["jobs"][0]["paper_ids"] == ["method-1"]
    assert jobs["jobs"][0]["prompt_hash"]


def test_process_survey_jobs_updates_topic_and_marks_done(tmp_path: Path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    data_dir.joinpath("papers.yaml").write_text(
        yaml.dump(
            [
                {
                    "id": "method-1",
                    "title": "A Strong World Model Method",
                    "abstract": "World model method.",
                    "paper_type": ["method"],
                    "tags": ["world model"],
                }
            ],
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    build_literature_surveys(
        data_dir,
        {"research": {"taxonomy": {"paper_types": [{"label": "method", "description": "Methods"}]}}},
        generated_at="2026-06-26T00:00:00Z",
        use_llm=False,
        enqueue_llm=True,
    )

    def fake_synthesis(topic, papers, tags):
        return {
            "outline": [
                "Mainstream direction: LLM enhanced",
                "Shared research pattern: LLM enhanced",
                "Key differences: LLM enhanced",
                "Trend evolution: LLM enhanced",
                "Open questions: LLM enhanced",
            ],
            "outline_zh": [
                "主流方向：LLM 增强",
                "研究共性：LLM 增强",
                "关键差异：LLM 增强",
                "趋势演进：LLM 增强",
                "开放问题：LLM 增强",
            ],
        }

    monkeypatch.setattr("scripts.literature_survey._llm_topic_synthesis", fake_synthesis)

    processed = process_survey_jobs(data_dir, {}, workers=1)

    surveys = yaml.safe_load((data_dir / "surveys.yaml").read_text(encoding="utf-8"))
    jobs = yaml.safe_load((data_dir / "survey_jobs.yaml").read_text(encoding="utf-8"))

    assert processed == 1
    assert surveys["topics"][0]["related_work_outline"][0] == "Mainstream direction: LLM enhanced"
    assert surveys["topics"][0]["related_work_outline_zh"][0] == "主流方向：LLM 增强"
    assert jobs["jobs"][0]["status"] == "done"
    assert jobs["jobs"][0]["attempts"] == 1
    assert jobs["jobs"][0]["error"] == ""
    assert surveys["topics"][0]["synthesis_status"] == "llm"
    assert "warning_survey_synthesis_fallback" not in surveys["topics"][0]["generation_notes"]


def test_process_survey_jobs_logs_and_persists_failure(tmp_path: Path, monkeypatch, capsys):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    data_dir.joinpath("papers.yaml").write_text(
        yaml.dump(
            [
                {
                    "id": "method-1",
                    "title": "A Strong World Model Method",
                    "paper_type": ["method"],
                    "tags": ["world model"],
                }
            ],
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    build_literature_surveys(
        data_dir,
        {"research": {"taxonomy": {"paper_types": [{"label": "method", "description": "Methods"}]}}},
        generated_at="2026-07-10T00:00:00Z",
        use_llm=False,
        enqueue_llm=True,
    )

    def fail_synthesis(topic, papers, tags):
        raise SurveySynthesisError(
            "invalid_json",
            "topic=method attempts=3/3 category=invalid_json reason=malformed response",
        )

    monkeypatch.setattr("scripts.literature_survey._llm_topic_synthesis", fail_synthesis)

    processed = process_survey_jobs(data_dir, {}, workers=1)

    output = capsys.readouterr().out
    jobs = yaml.safe_load((data_dir / "survey_jobs.yaml").read_text(encoding="utf-8"))
    assert processed == 0
    assert "[survey-worker] failed: method:" in output
    assert "category=invalid_json" in output
    assert jobs["jobs"][0]["status"] == "failed"
    assert "category=invalid_json" in jobs["jobs"][0]["error"]


def test_cad_literature_fallback_uses_cad_domain_instead_of_world_model_framing(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    data_dir.joinpath("papers.yaml").write_text(
        yaml.dump(
            [
                {
                    "id": "cad-method",
                    "title": "Text-to-CAD Program Generation",
                    "year": 2026,
                    "paper_type": ["method"],
                    "tags": ["CV", "AI", "CAD"],
                    "analysis": {
                        "innovations": ["Generates editable CAD programs from text prompts"],
                        "methodology": "Uses a language model to emit parametric CAD command sequences.",
                        "key_results": "Improves geometric validity and editability on CAD benchmarks.",
                        "limitations": ["Constraint satisfaction remains incomplete"],
                    },
                    "analysis_cn": {
                        "innovations": ["从文本提示生成可编辑 CAD 程序"],
                        "methodology": "使用语言模型输出参数化 CAD 命令序列。",
                        "key_results": "在 CAD 基准上提升几何有效性和可编辑性。",
                        "limitations": ["约束满足仍不完整"],
                    },
                    "score": {"read_first_score": 90},
                }
            ],
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    build_literature_surveys(
        data_dir,
        {
            "project": {"name": "Awesome AI4CAD Hub", "description": "AI papers for CAD and B-Rep modeling."},
            "research": {
                "keywords": ["AI for CAD", "B-Rep", "parametric CAD"],
                "taxonomy": {"paper_types": [{"label": "method", "description": "New AI methods for CAD generation."}]},
            },
        },
        generated_at="2026-06-26T00:00:00Z",
        use_llm=False,
    )

    topic = yaml.safe_load((data_dir / "surveys.yaml").read_text(encoding="utf-8"))["topics"][0]
    combined_en = " ".join(topic["related_work_outline"] + topic["literature_review"]["consensus"] + topic["literature_review"]["disagreements"])
    combined_zh = " ".join(topic["related_work_outline_zh"] + topic["literature_review_zh"]["共识"] + topic["literature_review_zh"]["分歧"])

    assert "AI4CAD" in combined_en
    assert "CAD model" in combined_en
    assert "world model" not in combined_en.lower()
    assert "AI4CAD" in combined_zh
    assert "CAD 模型" in combined_zh


def test_literature_review_synthesizes_lines_of_work_instead_of_tags(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    data_dir.joinpath("papers.yaml").write_text(
        yaml.dump(
            [
                {
                    "id": "robot-latent",
                    "title": "Latent Action World Models for Robot Planning",
                    "year": 2026,
                    "paper_type": ["method"],
                    "tags": ["RO", "world model", "CV"],
                    "analysis": {
                        "innovations": ["Learns compact latent states for action-conditioned robot planning"],
                        "methodology": "Predicts latent states under candidate actions and uses them inside a planner.",
                        "key_results": "Planning success improves on manipulation tasks against video-token baselines.",
                        "limitations": ["Only tested on one manipulation benchmark"],
                    },
                    "analysis_cn": {
                        "innovations": ["学习用于动作条件机器人规划的紧凑潜状态"],
                        "methodology": "在候选动作下预测潜状态，并把预测结果接入规划器。",
                        "key_results": "在操作任务中相对视频 token 基线提升规划成功率。",
                        "limitations": ["只在一个操作基准上测试"],
                    },
                    "score": {"read_first_score": 90},
                },
                {
                    "id": "driving-control",
                    "title": "Closed-Loop Driving World Model",
                    "year": 2026,
                    "paper_type": ["method"],
                    "tags": ["AI", "world models", "autonomous driving"],
                    "analysis": {
                        "innovations": ["Uses action-conditioned generation for closed-loop driving simulation"],
                        "methodology": "Rolls out controllable future scenes from ego actions and simulator state.",
                        "key_results": "Improves closed-loop robustness in driving simulation.",
                        "limitations": ["Limited evidence outside the driving simulator"],
                    },
                    "analysis_cn": {
                        "innovations": ["面向闭环驾驶仿真使用动作条件生成"],
                        "methodology": "基于自车动作和仿真状态滚动生成可控未来场景。",
                        "key_results": "提升驾驶仿真中的闭环鲁棒性。",
                        "limitations": ["驾驶仿真之外的证据有限"],
                    },
                    "score": {"read_first_score": 86},
                },
                {
                    "id": "eval-suite",
                    "title": "World Model Evaluation Suite",
                    "year": 2026,
                    "paper_type": ["method"],
                    "tags": ["benchmark", "world model"],
                    "analysis": {
                        "innovations": ["Defines stress tests for prediction, controllability, and decision utility"],
                        "methodology": "Builds benchmark tasks with baselines, metrics, and failure cases.",
                        "key_results": "Shows pixel fidelity and decision utility can disagree.",
                        "limitations": ["Benchmark coverage is still narrow"],
                    },
                    "analysis_cn": {
                        "innovations": ["定义预测、可控性和决策效用压力测试"],
                        "methodology": "构建包含基线、指标和失败案例的基准任务。",
                        "key_results": "显示像素保真度和决策效用可能不一致。",
                        "limitations": ["基准覆盖仍然较窄"],
                    },
                    "score": {"read_first_score": 82},
                },
            ],
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    build_literature_surveys(
        data_dir,
        {"research": {"taxonomy": {"paper_types": [{"label": "method", "description": "New methods and algorithms"}]}}},
        generated_at="2026-06-26T00:00:00Z",
        use_llm=False,
    )

    topic = yaml.safe_load((data_dir / "surveys.yaml").read_text(encoding="utf-8"))["topics"][0]
    review = topic["literature_review"]
    review_zh = topic["literature_review_zh"]

    assert {item["line"] for item in review["line_of_work_matrix"]} >= {
        "Method representation and objective design",
        "Planning and action-interface methods",
        "Method evidence and ablation protocol",
    }
    assert "RO" not in " ".join(review["disagreements"])
    assert "CV" not in " ".join(review["disagreements"])
    assert "tag" not in " ".join(review["disagreements"]).lower()
    assert "RO, world model, CV" not in " ".join(review["disagreements"])
    assert "Latent Action World Models for Robot Planning" not in " ".join(review["consensus"])
    assert "研究路线" in "".join(review_zh.keys())
    assert "标签" not in " ".join(review_zh["分歧"])


def test_literature_review_uses_topic_specific_research_lines(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    data_dir.joinpath("papers.yaml").write_text(
        yaml.dump(
            [
                {
                    "id": "method-repr",
                    "title": "Latent Objective Design for World Models",
                    "year": 2026,
                    "paper_type": ["method"],
                    "tags": ["world model", "latent"],
                    "analysis": {
                        "innovations": ["Introduces a latent training objective for compact predictive state learning"],
                        "methodology": "Compares representation objectives and ablations under a shared planner.",
                        "key_results": "Representation choice changes downstream planning success.",
                        "limitations": ["Limited evidence beyond the chosen objective family"],
                    },
                    "analysis_cn": {
                        "innovations": ["提出用于紧凑预测状态学习的潜变量训练目标"],
                        "methodology": "在共享规划器下比较表示目标和消融。",
                        "key_results": "表示选择会改变下游规划成功率。",
                        "limitations": ["所选目标族之外的证据有限"],
                    },
                    "score": {"read_first_score": 90},
                },
                {
                    "id": "application-robot",
                    "title": "World Models for Robot Manipulation",
                    "year": 2026,
                    "paper_type": ["application"],
                    "tags": ["robotics", "manipulation", "world model"],
                    "analysis": {
                        "innovations": ["Adapts world models to robotic manipulation tasks with contact-rich dynamics"],
                        "methodology": "Evaluates policies on manipulation tasks with object interaction and domain shifts.",
                        "key_results": "Robot task success improves in manipulation scenarios.",
                        "limitations": ["Transfer across robot embodiments remains unclear"],
                    },
                    "analysis_cn": {
                        "innovations": ["把世界模型适配到具有接触动力学的机器人操作任务"],
                        "methodology": "在包含物体交互和领域变化的操作任务上评测策略。",
                        "key_results": "机器人操作场景中的任务成功率提升。",
                        "limitations": ["跨机器人本体迁移仍不清楚"],
                    },
                    "score": {"read_first_score": 88},
                },
                {
                    "id": "system-stack",
                    "title": "Open-Source Real-Time World Model System",
                    "year": 2026,
                    "paper_type": ["system"],
                    "tags": ["system", "open-source", "real-time"],
                    "analysis": {
                        "innovations": ["Builds an open-source real-time world model stack"],
                        "methodology": "Integrates data ingestion, training, inference, and deployment into a runnable pipeline.",
                        "key_results": "The system supports reproducible end-to-end experiments.",
                        "limitations": ["External deployment validation is limited"],
                    },
                    "analysis_cn": {
                        "innovations": ["构建开源实时世界模型系统栈"],
                        "methodology": "把数据接入、训练、推理和部署集成为可运行流水线。",
                        "key_results": "系统支持可复现的端到端实验。",
                        "limitations": ["外部部署验证有限"],
                    },
                    "score": {"read_first_score": 86},
                },
            ],
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    build_literature_surveys(
        data_dir,
        {
            "research": {
                "taxonomy": {
                    "paper_types": [
                        {"label": "method", "description": "New methods and algorithms"},
                        {"label": "application", "description": "Domain applications"},
                        {"label": "system", "description": "Runnable systems and infrastructure"},
                    ]
                }
            }
        },
        generated_at="2026-06-26T00:00:00Z",
        use_llm=False,
    )

    topics = {topic["id"]: topic for topic in yaml.safe_load((data_dir / "surveys.yaml").read_text(encoding="utf-8"))["topics"]}

    method_lines = {item["line"] for item in topics["method"]["literature_review"]["line_of_work_matrix"]}
    application_lines = {item["line"] for item in topics["application"]["literature_review"]["line_of_work_matrix"]}
    system_lines = {item["line"] for item in topics["system"]["literature_review"]["line_of_work_matrix"]}

    assert "Method representation and objective design" in method_lines
    assert "Embodied and domain task transfer" in application_lines
    assert "Runnable pipelines and deployment stacks" in system_lines
    assert method_lines != application_lines
    assert method_lines != system_lines
    assert application_lines != system_lines
    assert topics["method"]["literature_review"]["consensus"] != topics["application"]["literature_review"]["consensus"]
    assert topics["application"]["literature_review_zh"]["研究路线矩阵"][0]["路线"] == "具身与领域任务迁移"
    assert topics["system"]["literature_review_zh"]["研究路线矩阵"][0]["路线"] == "可运行流水线与部署栈"
