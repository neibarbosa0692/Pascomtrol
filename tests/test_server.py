import json
import unittest

from server import EventHub


class EventHubTests(unittest.TestCase):
    def setUp(self):
        self.hub = EventHub()

    def read_event(self, client):
        return json.loads(client.get_nowait())

    def test_new_screen_receives_default_liturgy_color(self):
        client = self.hub.subscribe()
        self.assertEqual(self.read_event(client), {"type": "SET_COLOR", "color": "verde"})
        self.hub.unsubscribe(client)

    def test_new_screen_receives_active_overlay_after_reconnect(self):
        self.hub.publish({
            "type": "SHOW_LOWER_THIRD",
            "title": "Homilia",
            "subtitle": "Pe. João",
            "color": "branco",
        })
        client = self.hub.subscribe()
        events = [self.read_event(client), self.read_event(client)]
        self.assertEqual(events[0], {"type": "SET_COLOR", "color": "branco"})
        self.assertEqual(events[1]["type"], "SHOW_LOWER_THIRD")
        self.assertEqual(events[1]["title"], "Homilia")
        self.hub.unsubscribe(client)

    def test_hidden_overlay_is_not_replayed(self):
        self.hub.publish({"type": "SHOW_LOWER_THIRD", "title": "Aviso"})
        self.hub.publish({"type": "HIDE_LOWER_THIRD"})
        client = self.hub.subscribe()
        events = [self.read_event(client)]
        self.assertEqual(events, [{"type": "SET_COLOR", "color": "verde"}])
        self.hub.unsubscribe(client)

    def test_moments_progress_is_replayed_to_new_control_devices(self):
        state = {
            "type": "MOMENTS_STATE",
            "active_index": 4,
            "completed_indices": [0, 1, 2],
            "active_title": "Oração da Coleta",
            "active_subtitle": "Ritos Iniciais",
            "updated_at": 123456,
        }
        self.hub.publish(state)
        client = self.hub.subscribe()
        events = [self.read_event(client), self.read_event(client)]
        self.assertEqual(events[0]["type"], "SET_COLOR")
        self.assertEqual(events[1], state)
        self.assertEqual(self.hub.snapshot()["moments"]["active_index"], 4)
        self.hub.unsubscribe(client)

    def test_reading_and_animation_settings_are_replayed(self):
        reading = {
            "type": "SHOW_READING",
            "label": "Evangelho",
            "text": "Texto de teste",
            "page": "1/2",
            "mode": "card",
            "color": "roxo",
        }
        animations = {
            "type": "SET_ANIMATION_SETTINGS",
            "settings": {"entry": "fade", "exit": "fade"},
        }
        self.hub.publish(animations)
        self.hub.publish(reading)
        client = self.hub.subscribe()
        events = [self.read_event(client) for _ in range(3)]
        self.assertEqual(events[0]["type"], "SET_COLOR")
        self.assertEqual(events[0]["color"], "roxo")
        self.assertEqual(events[1], animations)
        self.assertEqual(events[2], reading)
        self.hub.unsubscribe(client)


if __name__ == "__main__":
    unittest.main()
