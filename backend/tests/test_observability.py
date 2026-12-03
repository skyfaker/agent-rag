from app.observability import get_trace_id, normalize_trace_id, trace_context


def test_trace_context_is_scoped_and_invalid_input_is_replaced() -> None:
    assert normalize_trace_id("trace-001") == "trace-001"
    assert normalize_trace_id("bad trace") is None
    before = get_trace_id()
    with trace_context("trace-001") as trace_id:
        assert trace_id == "trace-001"
        assert get_trace_id() == "trace-001"
    assert get_trace_id() == before

    with trace_context("bad trace") as trace_id:
        assert trace_id != "bad trace"
        assert get_trace_id() == trace_id
    assert get_trace_id() == before
