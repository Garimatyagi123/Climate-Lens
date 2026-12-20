import pytest
from app import create_app, db
from app.models import User

@pytest.fixture
def app():
    app=create_app({'TESTING':True,'WTF_CSRF_ENABLED':False,'SQLALCHEMY_DATABASE_URI':'sqlite:///:memory:','NASA_POWER_AUTOLOAD':False})
    with app.app_context(): db.create_all(); yield app; db.session.remove(); db.drop_all()

@pytest.fixture
def client(app): return app.test_client()

def test_landing_page(client):
    response=client.get('/'); assert response.status_code==200; assert b'ClimateLens' in response.data

def test_register_and_login(client):
    response=client.post('/auth/register',data={'name':'Researcher','email':'r@example.com','password':'VeryStrongPassword123'},follow_redirects=True)
    assert response.status_code==200
    response=client.post('/auth/login',data={'email':'r@example.com','password':'VeryStrongPassword123'},follow_redirects=True)
    assert response.status_code==200; assert b'Dashboard' in response.data

def test_dashboard_requires_login(client):
    response=client.get('/dashboard'); assert response.status_code in (302,401)


def test_logout_uses_post(client):
    client.post('/auth/register', data={'name':'Student','email':'s@example.com','password':'VeryStrongPassword123'})
    client.post('/auth/login', data={'email':'s@example.com','password':'VeryStrongPassword123'})
    assert client.get('/auth/logout').status_code == 405
    assert client.post('/auth/logout', follow_redirects=True).status_code == 200


def test_student_cannot_upload_or_open_admin(client):
    client.post('/auth/register', data={'name':'Student','email':'student@example.com','password':'VeryStrongPassword123'})
    client.post('/auth/login', data={'email':'student@example.com','password':'VeryStrongPassword123'})
    assert client.get('/upload').status_code == 403
    assert client.get('/administration/').status_code == 403
