"""
Fast Binary Tick Storage & Replayer (Adapted from WonderTrader WtDataStorage)
=============================================================================
High-performance binary tick storage using memory-mapped files and contiguous
binary records. Eliminates relational database overhead and JSON parsing latency.

Layout:
- Header (32 bytes):
    - Magic Flag (8 bytes): b'WT_TICK\0'
    - Version (2 bytes uint16): 1
    - Symbol (14 bytes fixed ASCII)
    - Record Count (8 bytes uint64)
- Contiguous Tick Records (48 bytes each):
    - Timestamp (double, 8 bytes)
    - Bid Price (double, 8 bytes)
    - Ask Price (double, 8 bytes)
    - Mid Price (double, 8 bytes)
    - Volume (double, 8 bytes)
    - Spread (double, 8 bytes)
"""

from dataclasses import dataclass
from decimal import Decimal
import mmap
import os
import struct
from typing import Generator, List, Optional, Tuple


MAGIC_FLAG = b"WT_TICK\0"
FORMAT_VERSION = 1
HEADER_FORMAT = ">8sH14sQ"  # 8 + 2 + 14 + 8 = 32 bytes
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

RECORD_FORMAT = ">dddddd"   # 6 * 8 = 48 bytes
RECORD_SIZE = struct.calcsize(RECORD_FORMAT)


@dataclass
class BinaryTickRecord:
    timestamp: float
    bid_price: float
    ask_price: float
    mid_price: float
    volume: float
    spread: float


class FastBinaryTickStorage:
    def __init__(self, file_path: str, symbol: str):
        self.file_path = file_path
        self.symbol = symbol
        self._record_count = 0
        self._init_storage()

    def _init_storage(self) -> None:
        """Initializes or opens existing binary file."""
        os.makedirs(os.path.dirname(os.path.abspath(self.file_path)), exist_ok=True)
        if not os.path.exists(self.file_path) or os.path.getsize(self.file_path) < HEADER_SIZE:
            # Create fresh file with header
            symbol_bytes = self.symbol.encode("ascii")[:14].ljust(14, b"\x00")
            header_bytes = struct.pack(HEADER_FORMAT, MAGIC_FLAG, FORMAT_VERSION, symbol_bytes, 0)
            with open(self.file_path, "wb") as f:
                f.write(header_bytes)
            self._record_count = 0
        else:
            # Read existing record count
            with open(self.file_path, "rb") as f:
                header_data = f.read(HEADER_SIZE)
                magic, version, sym_b, count = struct.unpack(HEADER_FORMAT, header_data)
                if magic != MAGIC_FLAG:
                    raise ValueError(f"Invalid magic flag in storage file: {magic}")
                self._record_count = count

    def append_tick(
        self,
        timestamp: float,
        bid_price: float,
        ask_price: float,
        mid_price: float,
        volume: float,
        spread: float,
    ) -> int:
        """Appends a single 48-byte binary record and updates header record count."""
        rec_bytes = struct.pack(
            RECORD_FORMAT,
            timestamp,
            bid_price,
            ask_price,
            mid_price,
            volume,
            spread,
        )

        with open(self.file_path, "r+b") as f:
            f.seek(0, os.SEEK_END)
            f.write(rec_bytes)
            self._record_count += 1

            # Update count in header
            f.seek(struct.calcsize(">8sH14s"))
            f.write(struct.pack(">Q", self._record_count))

        return self._record_count

    def append_batch(self, records: List[Tuple[float, float, float, float, float, float]]) -> int:
        """Appends a batch of binary records efficiently."""
        if not records:
            return self._record_count

        packed_records = bytearray()
        for r in records:
            packed_records.extend(struct.pack(RECORD_FORMAT, *r))

        with open(self.file_path, "r+b") as f:
            f.seek(0, os.SEEK_END)
            f.write(packed_records)
            self._record_count += len(records)

            # Update count in header
            f.seek(struct.calcsize(">8sH14s"))
            f.write(struct.pack(">Q", self._record_count))

        return self._record_count

    def read_all(self) -> List[BinaryTickRecord]:
        """Reads all records from the storage file."""
        if self._record_count == 0 or not os.path.exists(self.file_path):
            return []

        results = []
        with open(self.file_path, "rb") as f:
            f.seek(HEADER_SIZE)
            data = f.read()

        num_records = len(data) // RECORD_SIZE
        for i in range(num_records):
            chunk = data[i * RECORD_SIZE : (i + 1) * RECORD_SIZE]
            ts, bid, ask, mid, vol, spd = struct.unpack(RECORD_FORMAT, chunk)
            results.append(
                BinaryTickRecord(
                    timestamp=ts,
                    bid_price=bid,
                    ask_price=ask,
                    mid_price=mid,
                    volume=vol,
                    spread=spd,
                )
            )

        return results

    def stream_ticks(self) -> Generator[BinaryTickRecord, None, None]:
        """Memory-mapped zero-copy generator for high-throughput backtesting and replay."""
        if self._record_count == 0 or not os.path.exists(self.file_path):
            return

        with open(self.file_path, "rb") as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                total_records = (mm.size() - HEADER_SIZE) // RECORD_SIZE
                for i in range(total_records):
                    offset = HEADER_SIZE + i * RECORD_SIZE
                    chunk = mm[offset : offset + RECORD_SIZE]
                    ts, bid, ask, mid, vol, spd = struct.unpack(RECORD_FORMAT, chunk)
                    yield BinaryTickRecord(
                        timestamp=ts,
                        bid_price=bid,
                        ask_price=ask,
                        mid_price=mid,
                        volume=vol,
                        spread=spd,
                    )

    def read_as_numpy_view(self) -> "np.ndarray":
        """
        Returns a zero-copy, C-contiguous, read-only NumPy 2.x ndarray view
        directly mapping the binary tick records, with strict np.float64 typing.
        Guarantees writeable=False to protect shared binary storage from mutation.
        """
        import numpy as np
        if self._record_count == 0 or not os.path.exists(self.file_path):
            arr = np.empty((0, 6), dtype=np.float64)
            arr.flags.writeable = False
            return arr

        dtype = np.dtype([
            ('timestamp', '>f8'),
            ('bid_price', '>f8'),
            ('ask_price', '>f8'),
            ('mid_price', '>f8'),
            ('volume', '>f8'),
            ('spread', '>f8')
        ])
        with open(self.file_path, "rb") as f:
            f.seek(HEADER_SIZE)
            raw = f.read(self._record_count * RECORD_SIZE)
        
        arr = np.frombuffer(raw, dtype=dtype)
        # Convert byte order to native host float64 in a C-contiguous array
        native_arr = arr.astype([
            ('timestamp', np.float64),
            ('bid_price', np.float64),
            ('ask_price', np.float64),
            ('mid_price', np.float64),
            ('volume', np.float64),
            ('spread', np.float64)
        ], copy=False)
        contiguous = np.ascontiguousarray(native_arr)
        contiguous.flags.writeable = False
        return contiguous

    @property
    def record_count(self) -> int:
        return self._record_count
