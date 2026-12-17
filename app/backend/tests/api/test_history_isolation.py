import pytest
from fastapi.testclient import TestClient

from tests.conftest import seed_trip, stored_trips


@pytest.mark.usefixtures('fake_google')
def test_history_and_deletion_remain_scoped_to_active_identity(
    client: TestClient, db_session_factory
) -> None:
    bob_res = client.post('/api/v1/auth/google', json={'credential': 'bob'})
    assert bob_res.status_code == 200
    bob_id = bob_res.json()['usuario']['id']
    private = seed_trip(db_session_factory, bob_id, {'destino': 'Olinda'})

    alice_res = client.post(
        '/api/v1/auth/google', json={'credential': 'alice'}
    )
    assert alice_res.status_code == 200
    alice_id = alice_res.json()['usuario']['id']
    own = seed_trip(db_session_factory, alice_id, {'destino': 'Recife'})

    history = client.get('/api/v1/roteiros/minhas-viagens')
    assert history.status_code == 200
    assert len(history.json()['viagens']) == 1
    assert history.json()['viagens'][0]['id'] == own['id']
    assert history.json()['viagens'][0]['destino'] == 'Recife'
    assert history.json()['viagens'][0]['atrativos_fonte'] == 'catalogo_local'
    assert private['id'] not in history.text
    assert (
        client.delete(f'/api/v1/roteiros/{private["id"]}').status_code == 204
    )
    assert [
        trip['id'] for trip in stored_trips(db_session_factory, bob_id)
    ] == [private['id']]
    assert (
        client.post(
            '/api/v1/auth/google', json={'credential': 'bob'}
        ).status_code
        == 200
    )
    bob_history = client.get('/api/v1/roteiros/minhas-viagens').json()[
        'viagens'
    ]
    assert len(bob_history) == 1
    assert bob_history[0]['id'] == private['id']
    assert bob_history[0]['destino'] == 'Olinda'
    assert bob_history[0]['atrativos_fonte'] == 'catalogo_local'
