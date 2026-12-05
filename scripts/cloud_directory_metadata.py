"""Bounded private directory facts shared by source and archive verification."""


def directory_mode(mode):
    if (type(mode) is not int or not 0<=mode<=0o7777 or mode&0o7022
            or mode&0o500!=0o500):raise ValueError()


def directory_facts(value):
    if type(value) is not dict or not 0<len(value)<=512 or 'data' not in value:raise ValueError()
    result={}
    for path,fact in value.items():
        if (type(path) is not str or len(path)>512
                or (path!='data' and not path.startswith('data/')) or '\\' in path or '\0' in path
                or any(p in ('','.','..') for p in path.split('/'))
                or type(fact) is not dict or set(fact)!={'uid','gid','mode'}
                or any(type(fact[k]) is not int or not 0<=fact[k]<=2147483647 for k in ('uid','gid'))):raise ValueError()
        directory_mode(fact['mode']);result[path]=dict(fact)
    for path in result:
        if path!='data' and path.rsplit('/',1)[0] not in result:raise ValueError()
    return result


def verify_file_parents(files,directories):
    """Present source files need observed parents and cannot be directories."""
    for path,fact in files.items():
        if path in directories:raise ValueError()
        if fact.get('absent') is not True and path.startswith('data/'):
            if path.rsplit('/',1)[0] not in directories:raise ValueError()
