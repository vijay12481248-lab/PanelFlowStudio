"""Unit tests for PanelFlow Studio Hybrid AI Game Animation Pipeline."""

from pathlib import Path

from engine.animation_pipeline.director import AIAnimationDirector


def test_director_produces_all_player_and_enemy_animations_passing_qa(tmp_path: Path) -> None:
    director = AIAnimationDirector()

    player_pkg = director.produce_character(
        character_id="test_player",
        character_name="Test Player",
        role="player",
        output_dir=tmp_path / "player",
        godot_res_sheet_path="res://assets/sprites/test_player.png",
        godot_tres_out=tmp_path / "test_player.tres",
    )
    assert player_pkg.qa_report is not None
    assert player_pkg.qa_report.passed is True, f"Player QA issues: {player_pkg.qa_report.issues}"
    assert player_pkg.qa_report.passed_clips == 11
    assert (tmp_path / "test_player.tres").exists()
    assert (tmp_path / "player" / "test_player_review.html").exists()

    enemy_pkg = director.produce_character(
        character_id="test_enemy",
        character_name="Test Enemy",
        role="enemy",
        output_dir=tmp_path / "enemy",
        godot_res_sheet_path="res://assets/sprites/test_enemy.png",
        godot_tres_out=tmp_path / "test_enemy.tres",
    )
    assert enemy_pkg.qa_report is not None
    assert enemy_pkg.qa_report.passed is True, f"Enemy QA issues: {enemy_pkg.qa_report.issues}"
    assert enemy_pkg.qa_report.passed_clips == 6
    assert (tmp_path / "test_enemy.tres").exists()
