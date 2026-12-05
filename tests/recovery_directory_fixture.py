def directories(catalog):
    result={'data':dict(uid=0,gid=0,mode=0o700)}
    for path in catalog['inventory']:
        parts=path.split('/')[:-1];parent='data'
        for part in parts:
            parent+='/'+part;result[parent]=dict(uid=0,gid=0,mode=0o700)
    return result
