"""No real keystrokes, focus reads, permission prompts or host data."""
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'tools')]
import AppKit as A
import menubar as menu
import touchkeys as keyboard
import make_plugin_zip


class Permissions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app = A.NSApplication.sharedApplication()
        app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)

    def test_revocation_blocks_fire_before_post(self):
        kb = keyboard.ScreenKeyboard.alloc().initWithCallback_(None)
        kb.can_type = lambda:False
        kb.logger = Mock()
        with patch.object(keyboard, 'CGEventPost') as post, patch.object(keyboard,'press') as press:
            kb.fire_('a')
            kb.fire_('<SC:7>')
            kb.fire_(keyboard.IME)
            self.assertFalse(post.called or press.called or kb.logger.called)
        self.assertFalse(kb.visible)

    def test_no_permission_request_from_poll(self):
        d=menu.AppDelegate.alloc().init()
        d.kb, d.fw = Mock(visible=True), Mock()
        d.item_toggle, d.item_auto = Mock(), Mock()
        d.auto=True
        with patch.object(menu,'CGPreflightPostEventAccess',return_value=False), \
             patch.object(menu,'CGRequestPostEventAccess') as post, \
             patch.object(menu,'AXIsProcessTrustedWithOptions') as access:
            d.tick_(None)
            self.assertFalse(d.auto)
            self.assertFalse(d.fw.tick.called or post.called or access.called)
            d.kb.hide.assert_called()

    def test_auto_off_does_not_inspect_focus(self):
        d=menu.AppDelegate.alloc().init()
        d.kb, d.fw, d.auto = Mock(visible=True), Mock(), False
        with patch.object(menu,'CGPreflightPostEventAccess',return_value=True), \
             patch.object(menu,'AXIsProcessTrustedWithOptions') as access:
            d.tick_(None)
            self.assertFalse(d.fw.tick.called or access.called)

    def test_denial_is_not_an_opt_in(self):
        d=menu.AppDelegate.alloc().init()
        d.auto=False
        d.kb=Mock()
        with patch.object(menu,'CGPreflightPostEventAccess',return_value=True), \
             patch.object(menu,'AXIsProcessTrustedWithOptions',return_value=False), \
             patch.object(menu,'CGRequestPostEventAccess') as post, \
             patch.object(menu,'NSAlert') as dialog, patch.object(menu,'NSApplication'), \
             patch.object(menu,'NSWorkspace') as workspace:
            d.item_ax=Mock()
            dialog.alloc.return_value.init.return_value.runModal.return_value=1001
            d.toggleAuto_(None)
            self.assertFalse(d.auto or post.called or workspace.sharedWorkspace.called)

    def test_zip_never_forwards_key_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest,_,_=make_plugin_zip.build('0.1.3',out_dir=tmp)
            with zipfile.ZipFile(dest) as z:
                for name in z.namelist():
                    for marker in (b'TouchKeys.log', b'plugin key', b'.logger', b'tccutil'):
                        self.assertNotIn(marker,z.read(name))
                z.extractall(tmp)
            # PyObjC registers the same class names in both builds. As on
            # a real Mac, give the plugin and the independent app separate processes.
            subprocess.run([sys.executable,'-B','-c',"""
from unittest.mock import Mock,patch
import AppKit as A
import touchkeys_plugin as plugin
A.NSApplication.sharedApplication().setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
log=Mock()
ctl=plugin.create(log=log)
with patch.object(plugin.panel,'press',return_value=(True,False)) as press, \
        patch.object(plugin.panel,'CGEventPost') as post:
    ctl.kb.fire_('f')
    press.assert_called_once()
    assert not post.called and not log.called
ctl.close()
"""],cwd=tmp,check=True)


if __name__=='__main__':
    unittest.main()
