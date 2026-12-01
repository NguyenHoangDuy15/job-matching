"""S5-D06: sửa từ điển sau khi thử 10 JD ngoài kho — SOLID chỉ khi viết hoa + ngữ cảnh; thêm
React Query, Storybook, MISA."""

import pytest

from skillkit.levels.pipeline import SKILLS_YAML
from skillkit.matcher import SkillMatcher
from skillkit.taxonomy import load_taxonomy


@pytest.fixture(scope="module")
def m():
    return SkillMatcher(load_taxonomy(SKILLS_YAML))


def ids(m, text):
    return {h.skill_id for h in m.find(text)}


@pytest.mark.parametrize(
    "text",
    [
        "Solid understanding of components, props, state and lifecycle",
        "Strong and solid experience with REST APIs",
        "Có nền tảng solid về lập trình",
    ],
)
def test_solid_as_adjective_is_not_skill(m, text):
    assert "solid" not in ids(m, text)


@pytest.mark.parametrize(
    "text",
    [
        "Hiểu OOP, SOLID và design patterns",
        "Nắm vững nguyên lý SOLID, clean code",
        "Good knowledge of SOLID principles",
    ],
)
def test_solid_principles_still_found(m, text):
    assert "solid" in ids(m, text)


@pytest.mark.parametrize(
    ("text", "slug"),
    [
        ("Experience with React Query and Storybook", "react_query"),
        ("Data fetching with TanStack Query", "react_query"),
        ("Experience with React Query and Storybook", "storybook"),
        ("Sử dụng thành thạo phần mềm kế toán MISA", "misa"),
        ("State management (Provider, Riverpod, Bloc)", "flutter"),  # đã có sẵn
    ],
)
def test_new_skills(m, text, slug):
    assert slug in ids(m, text)
