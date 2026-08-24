"""Fixture-returning stubs. One per stage.

A stub is a drop-in for a real stage. Its job is to keep the Spine runnable so that side
plans can be built in any order and a failed side plan degrades instead of blocking.

Every stub marks its output as sample data and records a note, so a demo can never
accidentally present stubbed output as real.
"""
