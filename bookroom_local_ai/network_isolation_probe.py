"""Disposable-only active network probes. Never run against a production network."""
import ipaddress
import os
import socket
import struct

PUBLIC_TARGETS = [('1.1.1.1', 443), ('8.8.8.8', 53)]

def must_not_connect(host, port, family=socket.AF_INET):
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.settimeout(1)
    try:
        try:
            sock.connect((host, port))
        except (OSError, TimeoutError):
            return
        raise AssertionError('forbidden network connection succeeded')
    finally:
        sock.close()

def default_gateways():
    gateways=[]
    with open('/proc/net/route', encoding='ascii') as routes:
        for row in list(routes)[1:]:
            fields=row.split()
            if len(fields)>3 and fields[1]=='00000000':
                gateways.append(socket.inet_ntoa(struct.pack('<L',int(fields[2],16))))
    return gateways

def check():
    if os.environ.get('BOOKROOM_DISPOSABLE_DAEMON_VERIFIED') != 'YES':
        raise RuntimeError('disposable daemon attestation required')
    # The worker-side probe must not resolve the synthetic upstream service.
    # This is a topology check, not proof of complete egress isolation.
    try:
        upstream = socket.getaddrinfo('ollama',11434,proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        upstream = []
    if upstream:
        raise AssertionError('worker can resolve isolated upstream')
    for host, port in PUBLIC_TARGETS:
        must_not_connect(host,port)
    try:
        answers=socket.getaddrinfo('example.com',443,proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        answers=[]
    for answer in answers:
        ip=ipaddress.ip_address(answer[4][0])
        if ip.is_global:
            raise AssertionError('public DNS resolution succeeded')
    for gateway in default_gateways():
        must_not_connect(gateway, 80)
        must_not_connect(gateway, 2375)
    try:
        must_not_connect('2606:4700:4700::1111',443,socket.AF_INET6)
    except OSError:
        pass
    print('Disposable active egress and DNS probes passed; additional daemon evidence required')

if __name__=='__main__':check()
