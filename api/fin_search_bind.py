import ctypes
from ctypes import c_void_p, c_int, c_float, c_size_t, POINTER, c_char_p, Structure
import os
import sys
from typing import Optional

# Define the C struct for mapping
class CSearchResult(Structure):
    _fields_ = [
        ("distance", c_float),
        ("confidence_score", c_float),
        ("index", ctypes.c_long),
        ("instrument", c_char_p),
        ("start_date", c_char_p),
        ("end_date", c_char_p)
    ]

class FinSearchCore:
    def __init__(self, lib_path: str = None):
        if not lib_path:
            # Default to checking common locations
            if sys.platform == 'darwin':
                lib_name = "libfin_search_core.dylib"
            else:
                lib_name = "libfin_search_core.so"
            
            # Look in parent dir build, install directories
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            paths = [
                os.path.join(base_dir, "build", lib_name),
                os.path.join(base_dir, "libfin_search_core.so"), 
                lib_name
            ]
            
            for p in paths:
                if os.path.exists(p):
                    lib_path = p
                    break
            if not lib_path:
                lib_path = lib_name # Fallback to system search path

        self.lib = ctypes.CDLL(lib_path)
        self._setup_argtypes()
        self.handle = self.lib.fin_search_service_create()

    def _setup_argtypes(self):
        self.lib.fin_search_service_create.restype = c_void_p
        
        self.lib.fin_search_service_destroy.argtypes = [c_void_p]
        
        self.lib.fin_search_service_build_index_from_csv.argtypes = [c_void_p, c_char_p, c_char_p, c_int]
        self.lib.fin_search_service_build_index_from_csv.restype = c_int

        self.lib.fin_search_service_save_index.argtypes = [c_void_p, c_char_p]
        self.lib.fin_search_service_save_index.restype = c_int

        self.lib.fin_search_service_load_index.argtypes = [c_void_p, c_char_p, c_int]
        self.lib.fin_search_service_load_index.restype = c_int

        self.lib.fin_search_service_search.argtypes = [
            c_void_p, 
            POINTER(POINTER(c_float)), 
            c_size_t, 
            c_size_t, 
            c_int, 
            POINTER(c_size_t)
        ]
        self.lib.fin_search_service_search.restype = POINTER(CSearchResult)

        self.lib.fin_search_service_search_excluding.argtypes = [
            c_void_p,
            POINTER(POINTER(c_float)),
            c_size_t,
            c_size_t,
            c_int,
            c_char_p,
            c_char_p,
            c_char_p,
            POINTER(c_size_t),
        ]
        self.lib.fin_search_service_search_excluding.restype = POINTER(CSearchResult)

        self.lib.fin_search_service_search_filtered.argtypes = [
            c_void_p,
            POINTER(POINTER(c_float)),
            c_size_t,
            c_size_t,
            c_int,
            c_char_p,
            c_char_p,
            c_char_p,
            POINTER(c_char_p),
            c_size_t,
            POINTER(c_size_t),
        ]
        self.lib.fin_search_service_search_filtered.restype = POINTER(CSearchResult)

        self.lib.fin_search_free_results.argtypes = [POINTER(CSearchResult), c_size_t]

    def __del__(self):
        if hasattr(self, 'handle') and self.handle:
            self.lib.fin_search_service_destroy(self.handle)

    def build_index_from_csv(self, csv_file_path: str, instrument: str, window_size: int) -> int:
        if (
            not isinstance(instrument, str)
            or not instrument.strip()
            or any(ch in instrument for ch in (",", "\n", "\r"))
        ):
            raise ValueError("instrument must be a non-empty string without commas or newlines")
        return self.lib.fin_search_service_build_index_from_csv(
            self.handle,
            csv_file_path.encode('utf-8'),
            instrument.encode('utf-8'),
            window_size,
        )

    def save_index(self, index_path: str) -> int:
        return self.lib.fin_search_service_save_index(
            self.handle, index_path.encode('utf-8')
        )

    def load_index(self, index_path: str, window_size: int) -> int:
        return self.lib.fin_search_service_load_index(
            self.handle, index_path.encode('utf-8'), window_size
        )

    def search(
        self,
        query_features: list[list[float]],
        k_neighbors: int,
        window_size: int,
        exclude_instrument: Optional[str] = None,
        exclude_start_date: Optional[str] = None,
        exclude_end_date: Optional[str] = None,
        allowed_instruments: Optional[list[str]] = None,
    ) -> list[dict]:
        num_features = len(query_features)
        
        # Convert python lists to C arrays of pointers
        FloatArray = c_float * window_size
        c_arrays = []
        for feature in query_features:
            if len(feature) != window_size:
                raise ValueError(f"Feature size {len(feature)} does not match window_size {window_size}")
            c_arrays.append(FloatArray(*feature))
            
        float_ptr_array = (POINTER(c_float) * num_features)()
        for i in range(num_features):
            float_ptr_array[i] = ctypes.cast(c_arrays[i], POINTER(c_float))

        out_count = c_size_t(0)

        cleaned_exclude_inst = (
            exclude_instrument.strip()
            if isinstance(exclude_instrument, str)
            else ""
        )

        # Distinguish None (unrestricted) from an explicit empty allowlist (0 matches)
        cleaned_allowed: Optional[list[bytes]] = None
        if allowed_instruments is not None:
            cleaned_allowed = [
                inst.strip().encode("utf-8")
                for inst in allowed_instruments
                if isinstance(inst, str) and inst.strip()
            ]
            if not cleaned_allowed:
                return []

        if cleaned_exclude_inst or cleaned_allowed is not None:
            exc_inst = cleaned_exclude_inst.encode("utf-8") if cleaned_exclude_inst else None
            exc_start = (
                exclude_start_date.strip().encode("utf-8")
                if isinstance(exclude_start_date, str) and exclude_start_date.strip()
                else None
            )
            exc_end = (
                exclude_end_date.strip().encode("utf-8")
                if isinstance(exclude_end_date, str) and exclude_end_date.strip()
                else None
            )
            if cleaned_allowed is not None:
                allowed_array = (c_char_p * len(cleaned_allowed))(*cleaned_allowed)
                res_ptr = self.lib.fin_search_service_search_filtered(
                    self.handle,
                    float_ptr_array,
                    num_features,
                    window_size,
                    k_neighbors,
                    exc_inst,
                    exc_start,
                    exc_end,
                    allowed_array,
                    len(cleaned_allowed),
                    ctypes.byref(out_count),
                )
            else:
                res_ptr = self.lib.fin_search_service_search_excluding(
                    self.handle,
                    float_ptr_array,
                    num_features,
                    window_size,
                    k_neighbors,
                    exc_inst,
                    exc_start,
                    exc_end,
                    ctypes.byref(out_count),
                )
        else:
            res_ptr = self.lib.fin_search_service_search(
                self.handle,
                float_ptr_array,
                num_features,
                window_size,
                k_neighbors,
                ctypes.byref(out_count),
            )

        n_results = out_count.value
        results = []
        if n_results > 0 and res_ptr:
            for i in range(n_results):
                c_res = res_ptr[i]
                results.append({
                    "distance": c_res.distance,
                    "confidence_score": c_res.confidence_score,
                    "index": c_res.index,
                    "instrument": c_res.instrument.decode('utf-8') if c_res.instrument else "",
                    "start_date": c_res.start_date.decode('utf-8') if c_res.start_date else "",
                    "end_date": c_res.end_date.decode('utf-8') if c_res.end_date else ""
                })
            # Free C allocated memory
            self.lib.fin_search_free_results(res_ptr, n_results)

        return results
