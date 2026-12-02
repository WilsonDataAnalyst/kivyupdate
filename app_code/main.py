import os

from kivy.app import App
from kivy.clock import Clock
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.anchorlayout import AnchorLayout
GREEN=(0.1,0.7,0.2,1)
try:
    import updater  # provided by the .exe; absent when running main.py directly
except ImportError:
    updater = None

HERE = os.path.dirname(os.path.abspath(__file__))


def read_version():
    try:
        with open(os.path.join(HERE, "version.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "?"


class MainLayout(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=20, spacing=10, **kwargs)
        self.count = 0
        self.label = Label(text="how do you love us: 0", font_size=32)
        button = Button(text="im happy to cretate this", size_hint=(1, 0.3),background_normal="", background_color=(0.13, 0.1, 0.73, 1),
                color=(1, 1, 1, 1))
        button.bind(on_press=self.on_click)
        self.version = Label(text="Version " + read_version(), size_hint=(1, 0.08), font_size=14)
        self.notice = Label(text="", size_hint=(1, 0.08), font_size=14)
        self.me=AnchorLayout(size_hint=(0.9,None),height=200)
        self.me.add_widget(Label(text="it updated successfully",color=GREEN))
        self.add_widget(self.me)
        self.add_widget(self.label)
        self.add_widget(button)
        self.add_widget(self.version)
        self.add_widget(self.notice)
        Clock.schedule_interval(self.check_update_notice, 5)

    def on_click(self, instance):
        self.count += 1
        self.label.text = f"Clicks: {self.count}"

    def check_update_notice(self, dt):
        """Tell the user when a downloaded update is waiting for a restart."""
        if updater:
            v = updater.staged_version()
            if v:
                self.notice.text = f"Update {v} downloaded - restart the app to install it"


class MyApp(App):
    title = "My Kivy App"

    def build(self):
        return MainLayout()


if __name__ == "__main__":
    MyApp().run()
