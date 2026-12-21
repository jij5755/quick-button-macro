"""JYOR에서 고친 버튼을 매크로가 받아들이는지(2026-12-19). 프리셋은 임시 폴더의 가짜."""
import json
import os

import pytest

import jyor_sync

PRESET = os.path.join("presets", "시험.json")


def _btn(label, text, x, code="", label2=""):
    return dict(label=label, label2=label2, text=text, erp_code=code, x=x, y=10, width=150, height=40,
                custom_style=False, custom_size=False, custom_font=False, custom_color=False)


def _read(path=PRESET):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _edit(si, bi, path=PRESET, **new):
    """JYOR이 하는 것처럼 파일의 그 버튼만 바꿈."""
    data = _read(path)
    data["sets"][si]["buttons"][bi].update(new)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _remove(window, i):
    window.buttons.pop(i).deleteLater()
    window.button_data.pop(i)


@pytest.fixture
def window(tmp_path, monkeypatch):
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    monkeypatch.chdir(tmp_path)
    import jyor_link
    monkeypatch.setattr(jyor_link, "lookup", lambda codes, path=None: {})
    monkeypatch.setattr(jyor_sync, "FILE_LOCK", "QBM_Test_Lock_%d" % os.getpid())
    os.makedirs("presets")
    with open(PRESET, "w", encoding="utf-8") as f:
        json.dump({"global_settings": {}, "sets": [
            {"name": "#하나", "buttons": [_btn("가", "111", 10), _btn("나", "222", 200), _btn("다", "333", 400)]},
            {"name": "#둘", "buttons": [_btn("라", "444", 10), _btn("마", "555", 200)]}]}, f, ensure_ascii=False)
    with open("preset_meta.json", "w", encoding="utf-8") as f:
        json.dump({"last_preset": "시험"}, f, ensure_ascii=False)
    from main_window import QuickButtonMacro
    w = QuickButtonMacro()
    w._jyor_timer.stop()
    w._jyor_edit_timer.stop()              # 시험은 필요할 때 직접 부른다
    assert w.preset_combo.currentText() == "시험" and len(w.buttons) == 3
    yield w
    w.close()
    app.processEvents()


def test_poll_takes_edit_on_shown_page(window):
    _edit(0, 1, label="나나", label2="둘째", text="999", erp_code="35584")
    window._poll_jyor_edits()
    b = window.buttons[1]
    assert (b.main_label, b.sub_label, b.erp_code, window.button_data[1]["text"]) == ("나나", "둘째", "35584", "999")
    assert window.current_set_index == 0 and [x.main_label for x in window.buttons] == ["가", "나나", "다"]


def test_save_does_not_overwrite_edit_on_shown_or_other_page(window):
    _edit(0, 0, text="1110")
    _edit(1, 1, label="마마", erp_code="77")
    window.buttons[2].move(500, 60)        # 매크로에서 자리만 옮기고 저장
    window.save_sets()
    s = _read()["sets"]
    assert s[0]["buttons"][0]["text"] == "1110"
    assert (s[1]["buttons"][1]["label"], s[1]["buttons"][1]["erp_code"]) == ("마마", "77")
    assert (s[0]["buttons"][2]["x"], s[0]["buttons"][2]["y"]) == (500, 60)
    window.change_button_set(1)
    assert window.buttons[1].main_label == "마마"


def test_close_keeps_edit(window):
    _edit(1, 0, text="4440")
    window.close()
    assert _read()["sets"][1]["buttons"][0]["text"] == "4440"


def test_button_deleted_in_macro_after_edit_keeps_right_target(window):
    _edit(0, 2, label="다다")
    _remove(window, 0)
    window.save_current_set()
    window.save_sets()
    assert [x["label"] for x in _read()["sets"][0]["buttons"]] == ["나", "다다"]


def test_edited_button_deleted_in_macro_stays_deleted(window):
    _edit(0, 0, label="가가")
    _remove(window, 0)
    window.save_sets()
    assert [x["label"] for x in _read()["sets"][0]["buttons"]] == ["나", "다"]


def test_same_field_changed_in_macro_wins_other_field_merges(window):
    _edit(0, 1, label="JYOR", text="900")
    window.buttons[1].set_main_label("매크로")
    window.button_data[1]["label"] = "매크로"
    window.save_sets()
    b = _read()["sets"][0]["buttons"][1]
    assert (b["label"], b["text"]) == ("매크로", "900")


def test_own_save_is_not_external_and_different_shape_is_ignored(window):
    window.save_sets()
    assert window.preset_manager.take_external("시험") is None
    data = _read()
    data["sets"].append({"name": "#셋", "buttons": []})
    with open(PRESET, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    window._poll_jyor_edits()
    window.save_sets()
    assert len(_read()["sets"]) == 2       # 예전 동작 그대로(화면 것을 따름)


def test_broken_file_is_left_for_next_time(window):
    with open(PRESET, "w", encoding="utf-8") as f:
        f.write("{깨짐")
    window._poll_jyor_edits()
    assert [b.main_label for b in window.buttons] == ["가", "나", "다"]


def test_poll_rests_while_dialog_open(window, monkeypatch):
    import main_window
    monkeypatch.setattr(main_window.QApplication, "activeModalWidget", staticmethod(lambda: window))
    _edit(0, 0, label="가가")
    window._poll_jyor_edits()
    assert window.buttons[0].main_label == "가"
    window.save_sets()                     # 저장 직전에는 언제나 받는다
    assert window.buttons[0].main_label == "가가"


def test_edit_after_switching_preset(window):
    """다른 프리셋으로 바꾼 뒤에는 그 파일의 편집을 받는다."""
    window.preset_manager.save_preset("사본", _read())
    window.update_preset_list()
    window.preset_combo.setCurrentIndex(window.preset_combo.findText("사본"))
    assert window.preset_manager.seen_name == "사본"
    path = os.path.join("presets", "사본.json")
    _edit(0, 0, path=path, label="가가")
    window._poll_jyor_edits()
    assert window.buttons[0].main_label == "가가"


def test_locate_twins_by_position():
    v = {"label": "가", "label2": "", "text": "1", "erp_code": ""}
    mem = [(v, (10, 0)), (v, (30, 0))]     # 셋 중 가운데(20)를 지운 뒤
    assert jyor_sync.locate(mem, 2, v, (30, 0), 3) == 1
    assert jyor_sync.locate(mem, 1, v, (20, 0), 3) is None


def test_lock_can_nest():
    with jyor_sync.file_lock() as a, jyor_sync.file_lock() as b:
        assert a and b


def test_save_waits_for_file_held_briefly(window):
    """JYOR·백신이 파일을 잠깐 열고 있어도 저장 오류 없이 다시 시도한다."""
    import threading
    f = open(PRESET, "rb")
    t = threading.Timer(0.2, f.close)
    t.start()
    data = _read()
    data["sets"][0]["buttons"][0]["label"] = "잠깐 뒤"
    try:
        window.preset_manager._atomic_write_json(PRESET, data, indent=2)
    finally:
        t.join()
    assert _read()["sets"][0]["buttons"][0]["label"] == "잠깐 뒤"


def test_relinked_item_refreshes_price_line(window, monkeypatch):
    """품목을 바꾸면 가격 줄도 정기 갱신을 기다리지 않고 다시 읽는다."""
    asked = []
    monkeypatch.setattr(window, "refresh_jyor_info", lambda: asked.append([b.erp_code for b in window.buttons]))
    _edit(0, 0, erp_code="777")
    window._poll_jyor_edits()
    assert asked and asked[0][0] == "777"


# ---- JYOR 검색 설정(2026-12-21): 매크로는 보존만 ----
SET = {"jyor_search": "철드릴", "jyor_tap": "picker"}


def _extra(b):
    return {f: b[f] for f in jyor_sync.EXTRA if f in b}


def test_search_settings_survive_saves_on_both_pages(window):
    _edit(0, 1, **SET)
    _edit(1, 0, **SET)
    window._poll_jyor_edits()
    window.buttons[1].move(300, 70)
    window.save_current_set()
    window.save_sets()
    window.change_button_set(1)
    window.save_current_set()
    window.change_button_set(0)
    window.save_current_set()
    window.save_sets()
    s = _read()["sets"]
    assert [_extra(b) for b in s[0]["buttons"]] == [{}, SET, {}]          # 없는 버튼에는 빈 칸도 안 생김
    assert [_extra(b) for b in s[1]["buttons"]] == [SET, {}]


def test_search_settings_removed_in_jyor_stay_removed(window):
    _edit(0, 0, **SET)
    window._poll_jyor_edits()
    data = _read()
    for f in SET:
        del data["sets"][0]["buttons"][0][f]
    with open(PRESET, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    window._poll_jyor_edits()
    window.save_current_set()
    window.save_sets()
    assert _extra(_read()["sets"][0]["buttons"][0]) == {}


def test_search_settings_survive_close_and_restart(window):
    from main_window import QuickButtonMacro
    _edit(0, 2, **SET)
    window.close()
    w = QuickButtonMacro()
    try:
        assert _extra(w.button_data[2]) == SET
    finally:
        w._jyor_timer.stop()
        w._jyor_edit_timer.stop()
        w.close()
    assert _extra(_read()["sets"][0]["buttons"][2]) == SET


def test_search_settings_follow_copy_paste_and_quick_edit(window, monkeypatch):
    import main_window
    from PyQt5.QtCore import QPoint
    _edit(0, 1, **SET)
    window._poll_jyor_edits()
    window.copy_button(window.buttons[1])
    assert window.clipboard_handler.copy_widgets([window.buttons[1]])
    window.clipboard_handler.paste_widgets(window, QPoint(50, 200))
    assert [_extra(d) for d in window.button_data] == [{}, SET, {}, SET, SET]
    monkeypatch.setattr(main_window.QuickEditDialog, "exec_", lambda d: 1)
    window.save_current_set()
    window.quick_edit_buttons(0)
    assert [_extra(d) for d in window.button_data] == [{}, SET, {}, SET, SET]
    monkeypatch.setattr(main_window.QMessageBox, "information", lambda *a: None)
    for b in window.buttons:
        b.is_selected = True
    window.quick_edit_selected_buttons()
    assert [_extra(b) for b in _read()["sets"][0]["buttons"]] == [{}, SET, {}, SET, SET]
