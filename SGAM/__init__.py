try:
    import MySQLdb
except ModuleNotFoundError as error:
    if error.name != 'MySQLdb':
        raise
    import pymysql

    pymysql.install_as_MySQLdb()
