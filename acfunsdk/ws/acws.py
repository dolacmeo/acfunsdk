# coding=utf-8
# mypy: disable-error-code=attr-defined
"""AcWebSocket 兼容入口：保留旧版 run/close/restart/task/ans_task/reader 使用方式。"""
from __future__ import annotations

import logging
import queue
import threading
import time

from ._adapters import AcerCredentialAdapter
from .connection import Connection
from .exceptions import WSRemoteError

_READER_SENTINEL = object()

__author__ = 'dolacmeo'

__all__ = ('AcWebSocket',)

logger = logging.getLogger(__name__)


class AcWebSocket:
    """底层 WebSocket 兼容类：注册连接后阻塞运行，供旧代码/高级用法使用。"""

    def __init__(self, acer, ws_links: list[str] | None = None, origin: str | None = None,
                 role: str = 'live', **kwargs):
        self.acer = acer
        self.ws_links = ws_links
        self.origin = origin
        self.role = role
        self.kwargs = kwargs
        self.ws_link = None
        self.tasks: dict = {}
        self.commands: dict = {}
        self.is_register_done = False
        self.is_close = True
        self._conn: Connection | None = None
        self._closed_event = threading.Event()
        self._auth_provider = AcerCredentialAdapter(acer)
        self.protos = None
        self._keepalive_stop = threading.Event()
        self._keepalive_thread: threading.Thread | None = None
        self.keepalive_interval = float(kwargs.get('keepalive_interval', 10.0))
        self._reader_thread: threading.Thread | None = None
        self._reader_thread_queue: queue.Queue | None = None
        self._reader_queue: queue.Queue = queue.Queue()
        self._run_lock = threading.Lock()
        self._run_id = 0

    def run(self):
        """启动并阻塞运行，直到连接关闭；运行期间周期发送 Basic.KeepAlive 保活。"""
        with self._run_lock:
            self._run_id += 1
            run_id = self._run_id
            # 每次 run 使用独立的 closed/keepalive/reader 状态，避免 restart 时旧线程
            # 等待或清理新会话的状态。
            closed_event = threading.Event()
            self._closed_event = closed_event
            keepalive_stop = threading.Event()
            self._keepalive_stop = keepalive_stop
            self._reader_queue = queue.Queue()
            self.is_close = False
            self.is_register_done = False
        auth = self._auth_provider.auth()
        conn = Connection(auth, role=self.role, ws_links=self.ws_links, origin=self.origin,
                          request_timeout=float(self.kwargs.get('request_timeout', 10.0)),
                          transport_factory=self.kwargs.get('transport_factory'),
                          user_agent=self.kwargs.get('user_agent'),
                          cookie=self.kwargs.get('cookie'))
        conn.set_on_downstream(lambda header, payload: self._on_downstream(header, payload, run_id))
        conn.set_on_close(lambda: self._on_close(run_id))
        conn.set_on_register(lambda header, payload: self._on_register(header, payload, run_id))
        conn.set_on_send(self._record_task)
        with self._run_lock:
            if run_id != self._run_id:
                conn.close()
                return self
            self._conn = conn
            self.protos = conn.protos
            self.ws_link = conn.ws_links[0] if conn.ws_links else None
        register = getattr(self.acer, '_register_ws_session', None)
        if callable(register):
            register(self)
        try:
            conn.start()
            with self._run_lock:
                current = run_id == self._run_id
                if current:
                    self.is_register_done = True
                    if conn.ws_links:
                        idx = max(0, conn._attempt - 1) % len(conn.ws_links)
                        self.ws_link = conn.ws_links[idx]
            if not current:
                conn.close()
                return self
            self._start_keepalive(run_id, keepalive_stop)
            closed_event.wait()
        finally:
            with self._run_lock:
                current = run_id == self._run_id
            if current:
                self._stop_keepalive()
                self._stop_reader()
                self.is_close = True
                self.is_register_done = False
                closed_event.set()
        return self

    def _start_keepalive(self, run_id: int | None = None, stop_event: threading.Event | None = None):
        interval = self.keepalive_interval
        if interval <= 0:
            return
        stop = stop_event if stop_event is not None else self._keepalive_stop

        def loop():
            while not stop.wait(interval):
                if run_id is not None and run_id != self._run_id:
                    return
                if self.is_close or self._conn is None or not self._conn.is_open:
                    return
                try:
                    self.task(*self.protos.KeepAlive_Request())
                except Exception:
                    logger.debug('AcWebSocket KeepAlive 发送失败', exc_info=True)
                    return

        thread = threading.Thread(target=loop, name='acfunsdk-ws-keepalive', daemon=True)
        with self._run_lock:
            if run_id is not None and run_id != self._run_id:
                return
            self._keepalive_thread = thread
        thread.start()

    def _stop_keepalive(self):
        self._keepalive_stop.set()
        thread = self._keepalive_thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        self._keepalive_thread = None

    def _on_register(self, header, payload, run_id: int | None = None):
        if run_id is not None and run_id != self._run_id:
            return
        try:
            seq, command, result = self.protos.decode_payload(header, payload)
        except Exception:
            logger.exception('AcWebSocket 解析 Basic.Register 失败')
            return
        self.ans_task(seq, command, result)

    def _on_downstream(self, header, payload, run_id: int | None = None):
        if run_id is not None and run_id != self._run_id:
            return
        seq_id = int(getattr(header, 'seqId', 0) or 0)
        command_name = getattr(payload, 'command', '')
        if command_name == 'Push.ZtLiveInteractive.Message':
            try:
                if self._conn is not None and self._conn.is_open:
                    self._conn.send_ack(seq_id)
            except Exception:
                logger.debug('AcWebSocket Push Ack 发送失败', exc_info=True)
        try:
            seq, command, result = self.protos.decode_payload(header, payload)
        except WSRemoteError as exc:
            seq, command = seq_id, command_name or 'error'
            result = {'errorCode': exc.code, 'errorMsg': str(exc),
                      'command': command_name, 'seqId': seq_id}
        except Exception as exc:
            logger.debug('AcWebSocket 下行解码失败: %s', exc)
            seq, command, result = seq_id, command_name, None
        self.ans_task(seq, command, result)

    def _on_close(self, run_id: int | None = None):
        if run_id is not None and run_id != self._run_id:
            return
        self.is_close = True
        self.is_register_done = False
        self._closed_event.set()

    def _record_task(self, seq_id: int, command, content):
        now = time.time()
        self.tasks[str(seq_id)] = {'send': {'command': command, 'content': content, 'time': now}}
        self.commands.setdefault(command, []).append({'seqId': str(seq_id), 'way': 'send', 'time': now})

    def task(self, seq_id: int, command, content):
        """发送已编码帧；兼容旧签名并记录 tasks/commands。"""
        if self.is_close or self._conn is None:
            return False
        self._record_task(seq_id, command, content)
        self._conn.send_frame(seq_id, command, content)
        return True

    def ans_task(self, seq_id: int, command, result):
        """兼容旧接口：处理注册/配置响应后转交 reader。"""
        if command == 'Basic.Register':
            try:
                self.task(*self.protos.ClientConfigGet_Request())
            except Exception:
                logger.debug('发送 ClientConfigGet 失败', exc_info=True)
        elif command == 'Basic.ClientConfigGet':
            self.protos.client_config = result
            try:
                self.task(*self.protos.KeepAlive_Request())
            except Exception:
                logger.debug('发送 KeepAlive 失败', exc_info=True)
        self._dispatch_reader(seq_id, command, result)

    def _reader_overridden(self) -> bool:
        return getattr(self.reader, '__func__', None) is not AcWebSocket.reader

    def _ensure_reader_thread(self):
        reader_queue = self._reader_queue
        thread = self._reader_thread
        if (thread is not None and thread.is_alive()
                and self._reader_thread_queue is reader_queue):
            return
        thread = threading.Thread(target=self._reader_loop, args=(reader_queue,),
                                  name='acfunsdk-ws-reader', daemon=True)
        self._reader_thread = thread
        self._reader_thread_queue = reader_queue
        thread.start()

    def _reader_loop(self, reader_queue: queue.Queue):
        while True:
            item = reader_queue.get()
            if item is _READER_SENTINEL:
                return
            try:
                self.reader(*item)
            except Exception:
                logger.exception('AcWebSocket 兼容回调 reader 异常')

    def _dispatch_reader(self, seq_id: int, command, result):
        if not self._reader_overridden():
            self.reader(seq_id, command, result)
            return
        self._reader_queue.put((seq_id, command, result))
        self._ensure_reader_thread()

    def _stop_reader(self):
        thread = self._reader_thread
        if thread is not None and thread.is_alive():
            self._reader_queue.put(_READER_SENTINEL)
            if thread is not threading.current_thread():
                thread.join(timeout=1.0)
        self._reader_thread = None
        self._reader_thread_queue = None

    def reader(self, seq_id: int, command, result):
        """兼容旧接口：默认不处理，可由子类覆盖。"""
        pass

    def close(self):
        """关闭连接；若已注册则尽力发送 Unregister。"""
        self._stop_keepalive()
        conn = self._conn
        if conn is not None and conn.is_open:
            try:
                seq, cmd, frame = conn.protos.Unregister_Request()
                conn.send_frame(seq, cmd, frame)
            except Exception:
                pass
        if conn is not None:
            conn.set_on_close(None)
            conn.set_on_downstream(None)
            conn.set_on_register(None)
            conn.close()
        self._stop_reader()
        self.is_close = True
        self.is_register_done = False
        self._closed_event.set()

    def restart(self):
        """关闭后重新运行。"""
        self.close()
        return self.run()
