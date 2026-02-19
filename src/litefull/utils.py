
def find_own_ip(id):
	ipAddr =[]
	ipAddr.append("10")
	ipAddr.append("1")
	ipAddr.append(str(int(id)//100))
	ipAddr.append(str(int(id)%100))
	return ".".join(ipAddr)

def tag(obj):
	if not isinstance(obj, bytes):
		obj = obj.__tag__()
	return obj.hex()[:6]

def flatten(lst):
    for el in lst:
        if isinstance(el, list):
            yield from flatten(el)
        else:
            yield el
