import hashlib
import json
from datetime import datetime


class Block:
    def __init__(self, index, data, prev_hash):
        self.index = index
        self.timestamp = str(datetime.now())
        self.data = data
        self.prev_hash = prev_hash
        self.hash = self.create_hash()

    def create_hash(self):
        block_string = json.dumps({
            "index": self.index,
            "timestamp": self.timestamp,
            "data": self.data,
            "prev_hash": self.prev_hash
        }, sort_keys=True).encode()

        return hashlib.sha256(block_string).hexdigest()


class Blockchain:
    def __init__(self):
        self.chain = [self.create_genesis_block()]

    # 🔹 Genesis block
    def create_genesis_block(self):
        return Block(0, {"msg": "genesis"}, "0")

    # 🔹 Add block
    def add_block(self, data):
        prev = self.chain[-1]
        new_block = Block(len(self.chain), data, prev.hash)
        self.chain.append(new_block)

    # 🔹 Verify message using hash (SAFE VERSION)
    def verify_message(self, msg_hash):
        for block in self.chain:
            if isinstance(block.data, dict):
                if block.data.get("hash") == msg_hash:
                    return True
        return False

    # 🔹 Get all emotions (used in analytics)
    def get_emotions(self):
        emotions = []
        for block in self.chain:
            if isinstance(block.data, dict):
                if "emotion" in block.data:
                    emotions.append(block.data["emotion"])
        return emotions

    # 🔹 Filter data by type (chat / manual / auto)
    def get_by_type(self, type_name):
        data_list = []
        for block in self.chain:
            if isinstance(block.data, dict):
                if block.data.get("type") == type_name:
                    data_list.append(block.data)
        return data_list

    # 🔹 Debug / Demo: print full chain
    def print_chain(self):
        for block in self.chain:
            print({
                "index": block.index,
                "time": block.timestamp,
                "data": block.data,
                "prev_hash": block.prev_hash,
                "hash": block.hash
            })

    # 🔹 Validate full blockchain integrity
    def is_chain_valid(self):
        for i in range(1, len(self.chain)):
            current = self.chain[i]
            prev = self.chain[i - 1]

            # Check hash integrity
            if current.hash != current.create_hash():
                return False

            # Check chain linking
            if current.prev_hash != prev.hash:
                return False

        return True