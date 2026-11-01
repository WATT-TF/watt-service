from watt_be.users import User


def test_user_without_db_has_no_id():
    # DB 없이 개발할 때는 id 가 없고 이력도 저장하지 않는다(app.state.store 가 None)
    user = User(None, "syn-user", "syn-user", None)
    assert user.id is None and user.login_id == user.name
