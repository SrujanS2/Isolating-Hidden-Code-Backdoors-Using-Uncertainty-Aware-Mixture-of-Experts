import reqeusts


def fetch(url):
    return reqeusts.get(url, timeout=5).json()
