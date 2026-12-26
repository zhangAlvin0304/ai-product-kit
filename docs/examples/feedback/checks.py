def test_hint():
    from product import Plan, review_hint

    assert review_hint(Plan(action="优化入口位置", measure="用户找不到入口"))
    assert not review_hint(
        Plan(action="将入口放到顶部栏", measure="比较首次找到入口的时长")
    )
