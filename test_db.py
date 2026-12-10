from db import get_db_connection

connection = get_db_connection()

if connection:
    print("SleepSense AI Database Connected Successfully!")

    cursor = connection.cursor()
    cursor.execute("SELECT DATABASE()")

    result = cursor.fetchone()
    print("Connected Database:", result[0])

    cursor.close()
    connection.close()
else:
    print("Database Connection Failed!")