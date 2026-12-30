"""Bounded transport of Standalone cognition; no canonical filesystem access."""
import http.client
import re
import socket
import threading
import time

from .wire import decode_json

MAX_BODY = 16 * 1024 * 1024
IDLE_TIMEOUT = 5.0
TOTAL_TIMEOUT = 10.0
MESSAGES = {
    'UPSTREAM_UNREACHABLE': 'Standalone unavailable',
    'UPSTREAM_TIMEOUT': 'Standalone read timed out',
    'UPSTREAM_REDIRECT_REFUSED': 'Redirect refused',
    'UPSTREAM_HTTP_ERROR': 'Unexpected HTTP status',
    'UPSTREAM_RESPONSE_TOO_LARGE': 'Response exceeds size limit',
    'UPSTREAM_RESPONSE_INVALID': 'Invalid Standalone response',
    'UPSTREAM_IDENTITY_MISMATCH': 'Unexpected instance identity',
    'INVALID_ARGUMENTS': 'This tool accepts no arguments or continuation input',
    'ADAPTER_BUSY': 'A read is already in progress',
    'ADAPTER_INTERNAL_ERROR': 'Adapter read failed',
}

def failure(code, status=None):
    return dict(schemaVersion=1, kind='adapter_failure', httpStatus=status,
                upstream=None, diagnostic=dict(code=code, message=MESSAGES[code]))

class InvalidResponse(ValueError):
    pass

class IdentityMismatch(ValueError):
    pass

def require(condition):
    if not condition:
        raise InvalidResponse()

def validate_body(body, status, expected):
    require(type(body) is dict and set(body) == {
        'schemaVersion','currentness','identity','definition','assessment','binding','error'})
    require(type(body['schemaVersion']) is int and body['schemaVersion'] == 1)
    error = body['error']
    if error is not None:
        require(type(error) is dict and set(error) == {'code','message'})
        require(all(type(v) is str for v in error.values()))
    if status in (500,503):
        require(body['currentness']=='ERROR' and error is not None)
        require(all(body[k] is None for k in ('identity','definition','assessment','binding')))
        codes = {'INTERNAL_ERROR'} if status == 500 else {
            'INSTANCE_INVALID','UNSUPPORTED_SCHEMA','INPUT_UNAVAILABLE','INVALID_STATE',
            'INVALID_DEFINITION','UNSUPPORTED_CONTENT','UNSTABLE_INPUT'}
        require(error['code'] in codes)
        return
    require(all(type(body[k]) is dict for k in ('identity','definition','assessment','binding')))
    ident=body['identity']
    require(set(ident)=={'schemaVersion','instanceId','definitionSource','components','establishedAt','actor'})
    require(type(ident['schemaVersion']) is int and ident['schemaVersion']==1)
    require(all(type(ident[k]) is str and ident[k] for k in ('instanceId','definitionSource','establishedAt','actor')))
    require(re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*',ident['instanceId']) is not None)
    require(type(ident['components']) is dict and set(ident['components'])=={'definitionAdapter','panelValidator'})
    require(all(type(v) is str and v for v in ident['components'].values()))
    binding=body['binding']
    require(all(type(binding.get(k)) is str for k in ('mismatch','definitionDigest','boundDefinitionDigest')))
    require(type(binding.get('bindingRevision')) is int and binding['bindingRevision']>=0)
    if status==200:
        require(body['currentness']=='CURRENT' and binding['mismatch']=='none' and error is None)
    else:
        require(status==409 and body['currentness']=='NON_CURRENT' and error is not None)
        require(binding['mismatch'] in {'DEFINITION_REVIEW_REQUIRED','DEFINITION_SHAPE_MIGRATION_REQUIRED'})
        require(error['code']==binding['mismatch'])
    if any(ident[k]!=expected[k] for k in expected):
        raise IdentityMismatch()

class ReadOperation:
    """One connection, also closable by the protocol cancellation path."""
    def __init__(self, port, expected):
        self.port, self.expected = port, expected
        self._lock=threading.Lock()
        self._connection=None
        self._socket=None
        self._cancelled=False

    def cancel(self):
        with self._lock:
            self._cancelled=True
            connection=self._connection
            if connection is not None:
                if self._socket is not None:
                    try:
                        self._socket.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                connection.close()

    def run(self):
        status=None
        connection=http.client.HTTPConnection('127.0.0.1', self.port, timeout=IDLE_TIMEOUT)
        deadline=time.monotonic()+TOTAL_TIMEOUT
        expired=threading.Event()
        response=None
        def expire():
            expired.set()
            self.cancel()
        watchdog=threading.Timer(TOTAL_TIMEOUT,expire)
        watchdog.daemon=True
        watchdog.start()
        try:
            with self._lock:
                if self._cancelled:
                    return failure('UPSTREAM_UNREACHABLE')
                self._connection=connection
            connection.connect()
            sock=connection.sock
            with self._lock:
                self._socket=sock
                if self._cancelled:
                    raise TimeoutError() if expired.is_set() else OSError()
            def timeout():
                remaining=deadline-time.monotonic()
                if remaining<=0:
                    raise TimeoutError()
                sock.settimeout(min(IDLE_TIMEOUT,remaining))
            timeout()
            connection.request('GET','/v1/cognition',headers={'Accept':'application/json','Connection':'close'})
            timeout()
            response=connection.getresponse()
            status=response.status
            if 300<=status<400:
                return failure('UPSTREAM_REDIRECT_REFUSED',status)
            if status not in (200,409,500,503):
                return failure('UPSTREAM_HTTP_ERROR',status)
            lengths=response.headers.get_all('Content-Length',[])
            require(len(lengths)==1 and re.fullmatch(r'[0-9]+',lengths[0]) is not None)
            # Avoid unbounded integer conversion of a hostile header.
            if len(lengths[0])>10 or int(lengths[0])>MAX_BODY:
                return failure('UPSTREAM_RESPONSE_TOO_LARGE',status)
            length=int(lengths[0])
            require(not response.headers.get_all('Transfer-Encoding'))
            enc=response.headers.get_all('Content-Encoding',[])
            require(not enc or (len(enc)==1 and enc[0].lower()=='identity'))
            content_types=response.headers.get_all('Content-Type',[])
            require(len(content_types)==1 and re.fullmatch(
                r'application/json(?:\s*;\s*charset=(?:utf-8|"utf-8"))?',content_types[0],re.I) is not None)
            chunks=[]
            remaining=length
            while remaining:
                timeout()
                chunk=response.read1(min(65536,remaining))
                require(bool(chunk))
                chunks.append(chunk)
                remaining-=len(chunk)
            if time.monotonic()>deadline:
                raise TimeoutError()
            body=decode_json(b''.join(chunks))
            validate_body(body,status,self.expected)
            return dict(schemaVersion=1,kind='cognition' if status in (200,409) else 'upstream_failure',
                        httpStatus=status,upstream=body,diagnostic=None)
        except IdentityMismatch:
            return failure('UPSTREAM_IDENTITY_MISMATCH',status)
        except (TimeoutError,socket.timeout):
            return failure('UPSTREAM_TIMEOUT',status)
        except (ValueError,UnicodeError,RecursionError,http.client.HTTPException):
            return failure('UPSTREAM_TIMEOUT' if expired.is_set() else 'UPSTREAM_RESPONSE_INVALID',status)
        except OSError:
            return failure('UPSTREAM_TIMEOUT' if expired.is_set() else 'UPSTREAM_UNREACHABLE',status)
        except Exception:
            return failure('ADAPTER_INTERNAL_ERROR',status)
        finally:
            watchdog.cancel()
            if response is not None:
                response.close()
            connection.close()
            with self._lock:
                self._connection=None
                self._socket=None
