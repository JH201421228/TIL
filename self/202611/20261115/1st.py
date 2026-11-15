import base64

val_id = b"admin"
val_pw = b"nimda"

for _ in range(20):
    val_id = base64.b64encode(val_id)
    val_pw = base64.b64encode(val_pw)
    
val_id = val_id.decode()
val_pw = val_pw.decode()

replce_map = {
    "1": "!",
    "2": "@",
    "3": "$",
    "4": "^",
    "5": "&",
    "6": "*",
    "7": "(",
    "8": ")" 
}

for k, v in replce_map.items():
    val_id = val_id.replace(k, v)
    val_pw = val_pw.replace(k, v)
    
print(val_id)
print(val_pw)