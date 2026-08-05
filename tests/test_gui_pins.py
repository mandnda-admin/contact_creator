def test_gui_pins_keep_starlette_below_14():
    from contact_creator.gui_pins import GUI_PINS, STARLETTE, STREAMLIT

    assert "streamlit" in STREAMLIT and "<1.57" in STREAMLIT
    assert "starlette" in STARLETTE and "<1.4" in STARLETTE
    assert len(GUI_PINS) >= 3
