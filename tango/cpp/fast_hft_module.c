/**
 * Native Python C-Extension for Ultra-Fast HFT Operations.
 * Compiled directly with Python C-API for zero FFI boxing overhead.
 * Robust, cross-platform, Python 3.10-3.13 & Free-Threaded 3.13t compatible.
 *
 * FEATURING:
 * 1. Zero-Copy Buffer Protocol (Py_buffer) for arrays/views
 * 2. Explicit GIL Release (Py_BEGIN_ALLOW_THREADS / Py_END_ALLOW_THREADS)
 * 3. Free-Threading Py_mod_gil Slot Declaration (PEP 703)
 * 4. Safe Exception Propagation into Python exceptions (no SIGABRT)
 */

#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <math.h>

static PyObject* py_fast_micro_price(PyObject* self, PyObject* args) {
    double p_bid, q_bid, p_ask, q_ask;
    if (!PyArg_ParseTuple(args, "dddd", &p_bid, &q_bid, &p_ask, &q_ask)) {
        return NULL;
    }

    const double total_qty = q_bid + q_ask;
    if (total_qty <= 0.0) {
        return PyFloat_FromDouble((p_bid + p_ask) * 0.5);
    }

    const double micro_price = ((q_bid * p_ask) + (q_ask * p_bid)) / total_qty;
    return PyFloat_FromDouble(micro_price);
}

static PyObject* py_fast_order_book_imbalance(PyObject* self, PyObject* args) {
    PyObject* bids_obj;
    PyObject* asks_obj;
    int depth = 5;

    if (!PyArg_ParseTuple(args, "OO|i", &bids_obj, &asks_obj, &depth)) {
        return NULL;
    }

    if (!PyList_Check(bids_obj) || !PyList_Check(asks_obj)) {
        PyErr_SetString(PyExc_TypeError, "bids and asks must be lists");
        return NULL;
    }

    const Py_ssize_t n_bids = PyList_GET_SIZE(bids_obj);
    const Py_ssize_t n_asks = PyList_GET_SIZE(asks_obj);

    int k = depth;
    if (k > n_bids) k = (int)n_bids;
    if (k > n_asks) k = (int)n_asks;

    if (k <= 0) {
        return PyFloat_FromDouble(0.0);
    }

    double bid_sum = 0.0;
    double ask_sum = 0.0;

    for (int i = 0; i < k; ++i) {
        PyObject* b_item = PyList_GET_ITEM(bids_obj, i);
        PyObject* a_item = PyList_GET_ITEM(asks_obj, i);
        bid_sum += PyFloat_AsDouble(b_item);
        ask_sum += PyFloat_AsDouble(a_item);
    }

    const double total_sum = bid_sum + ask_sum;
    if (total_sum <= 0.0) {
        return PyFloat_FromDouble(0.0);
    }

    const double obi = (bid_sum - ask_sum) / total_sum;
    return PyFloat_FromDouble(obi);
}

static PyObject* py_fast_avellaneda_stoikov(PyObject* self, PyObject* args) {
    double mid, inv, gamma, sigma_sq, half_spread;
    if (!PyArg_ParseTuple(args, "ddddd", &mid, &inv, &gamma, &sigma_sq, &half_spread)) {
        return NULL;
    }

    double bid = 0.0, ask = 0.0, res = 0.0;

    // Release GIL for math calculations
    Py_BEGIN_ALLOW_THREADS
    res = mid - (inv * gamma * sigma_sq);
    bid = res - half_spread;
    ask = res + half_spread;
    Py_END_ALLOW_THREADS

    return Py_BuildValue("(ddd)", bid, ask, res);
}

static PyObject* py_fast_ewma_volatility(PyObject* self, PyObject* args) {
    double prev_var, ret_sq, lambda;
    if (!PyArg_ParseTuple(args, "ddd", &prev_var, &ret_sq, &lambda)) {
        return NULL;
    }

    const double new_var = (lambda * prev_var) + ((1.0 - lambda) * ret_sq);
    return PyFloat_FromDouble(new_var);
}

static PyObject* py_fast_adverse_selection_check(PyObject* self, PyObject* args) {
    double micro_p, mid_p, thresh;
    if (!PyArg_ParseTuple(args, "ddd", &micro_p, &mid_p, &thresh)) {
        return NULL;
    }

    if (mid_p <= 0.0) {
        return PyLong_FromLong(0);
    }

    const double diff_bps = (fabs(micro_p - mid_p) / mid_p) * 10000.0;
    return PyLong_FromLong(diff_bps >= thresh ? 1 : 0);
}

static PyObject* py_fast_cross_arbitrage_spread(PyObject* self, PyObject* args) {
    double bid_b, ask_a, fee_a, fee_b;
    if (!PyArg_ParseTuple(args, "dddd", &bid_b, &ask_a, &fee_a, &fee_b)) {
        return NULL;
    }

    if (ask_a <= 0.0) {
        return PyFloat_FromDouble(-9999.0);
    }

    const double gross_spread_bps = ((bid_b - ask_a) / ask_a) * 10000.0;
    const double net_spread_bps = gross_spread_bps - (fee_a + fee_b);
    return PyFloat_FromDouble(net_spread_bps);
}

/**
 * Zero-Copy Buffer Protocol VWAP:
 * Operates directly on contiguous memory (NumPy arrays, array.array, memoryview)
 * Releases GIL during loop execution. Zero copy, zero allocation.
 */
static PyObject* py_fast_zero_copy_vwap(PyObject* self, PyObject* args) {
    PyObject* prices_obj;
    PyObject* volumes_obj;
    if (!PyArg_ParseTuple(args, "OO", &prices_obj, &volumes_obj)) {
        return NULL;
    }

    Py_buffer p_buf, v_buf;
    if (PyObject_GetBuffer(prices_obj, &p_buf, PyBUF_SIMPLE) != 0) {
        PyErr_SetString(PyExc_TypeError, "prices must support buffer protocol (e.g. array, numpy, memoryview)");
        return NULL;
    }
    if (PyObject_GetBuffer(volumes_obj, &v_buf, PyBUF_SIMPLE) != 0) {
        PyBuffer_Release(&p_buf);
        PyErr_SetString(PyExc_TypeError, "volumes must support buffer protocol (e.g. array, numpy, memoryview)");
        return NULL;
    }

    const Py_ssize_t n_items = p_buf.len / sizeof(double);
    const Py_ssize_t n_vols = v_buf.len / sizeof(double);
    const Py_ssize_t count = (n_items < n_vols) ? n_items : n_vols;

    const double* p_ptr = (const double*)p_buf.buf;
    const double* v_ptr = (const double*)v_buf.buf;

    double pv_sum = 0.0;
    double v_sum = 0.0;

    // Explicit GIL release during heavy buffer computation
    Py_BEGIN_ALLOW_THREADS
    for (Py_ssize_t i = 0; i < count; ++i) {
        pv_sum += p_ptr[i] * v_ptr[i];
        v_sum += v_ptr[i];
    }
    Py_END_ALLOW_THREADS

    PyBuffer_Release(&p_buf);
    PyBuffer_Release(&v_buf);

    const double vwap = (v_sum > 0.0) ? (pv_sum / v_sum) : 0.0;
    return PyFloat_FromDouble(vwap);
}

/**
 * PEP 590 Vectorcall Protocol:
 * Eliminates heap allocation of PyTupleObject for positional arguments.
 * Arguments are passed on the C call stack as (PyObject* const* args, Py_ssize_t nargs).
 */
static PyObject* py_fast_vectorcall_spread(PyObject* self, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 4) {
        PyErr_SetString(PyExc_TypeError, "vectorcall_spread requires exactly 4 arguments: (bid_b, ask_a, fee_a, fee_b)");
        return NULL;
    }

    const double bid_b = PyFloat_AsDouble(args[0]);
    const double ask_a = PyFloat_AsDouble(args[1]);
    const double fee_a = PyFloat_AsDouble(args[2]);
    const double fee_b = PyFloat_AsDouble(args[3]);

    if (ask_a <= 0.0) {
        return PyFloat_FromDouble(-9999.0);
    }

    const double gross_spread_bps = ((bid_b - ask_a) / ask_a) * 10000.0;
    const double net_spread_bps = gross_spread_bps - (fee_a + fee_b);
    return PyFloat_FromDouble(net_spread_bps);
}

/**
 * PEP 590 Vectorcall Zero-Copy VWAP:
 * Reads buffer views directly from vectorcall stack pointers without argument tuple packing.
 */
static PyObject* py_fast_vectorcall_vwap(PyObject* self, PyObject* const* args, Py_ssize_t nargs) {
    if (nargs != 2) {
        PyErr_SetString(PyExc_TypeError, "vectorcall_vwap requires exactly 2 buffer arguments: (prices, volumes)");
        return NULL;
    }

    Py_buffer p_buf, v_buf;
    if (PyObject_GetBuffer(args[0], &p_buf, PyBUF_SIMPLE) != 0) {
        PyErr_SetString(PyExc_TypeError, "prices must support buffer protocol");
        return NULL;
    }
    if (PyObject_GetBuffer(args[1], &v_buf, PyBUF_SIMPLE) != 0) {
        PyBuffer_Release(&p_buf);
        PyErr_SetString(PyExc_TypeError, "volumes must support buffer protocol");
        return NULL;
    }

    const Py_ssize_t n_items = p_buf.len / sizeof(double);
    const Py_ssize_t n_vols = v_buf.len / sizeof(double);
    const Py_ssize_t count = (n_items < n_vols) ? n_items : n_vols;

    const double* p_ptr = (const double*)p_buf.buf;
    const double* v_ptr = (const double*)v_buf.buf;

    double pv_sum = 0.0;
    double v_sum = 0.0;

    Py_BEGIN_ALLOW_THREADS
    for (Py_ssize_t i = 0; i < count; ++i) {
        pv_sum += p_ptr[i] * v_ptr[i];
        v_sum += v_ptr[i];
    }
    Py_END_ALLOW_THREADS

    PyBuffer_Release(&p_buf);
    PyBuffer_Release(&v_buf);

    const double vwap = (v_sum > 0.0) ? (pv_sum / v_sum) : 0.0;
    return PyFloat_FromDouble(vwap);
}

/**
 * Check if a PyObject* is marked as immortal under Python 3.12+ / 3.13 PEP 683.
 * Immortal objects have refcount 0xFFFFFFFF (4294967295) and never trigger atomic refcount cache bounces.
 */
static PyObject* py_fast_is_immortal(PyObject* self, PyObject* args) {
    PyObject* obj;
    if (!PyArg_ParseTuple(args, "O", &obj)) {
        return NULL;
    }

    // PEP 683 immortal check: refcount == (uint32_t)-1 or Py_REFCNT == 4294967295ULL
    const Py_ssize_t refcnt = Py_REFCNT(obj);
    const int is_imm = (refcnt == (Py_ssize_t)4294967295ULL || refcnt == (Py_ssize_t)0xFFFFFFFF);
    return PyBool_FromLong(is_imm);
}

#ifndef _PyCFunction_CAST
#define _PyCFunction_CAST(func) ((PyCFunction)(void(*)(void))(func))
#endif

static PyMethodDef FastHftMethods[] = {
    {"micro_price", py_fast_micro_price, METH_VARARGS, "Compute queue-weighted micro price"},
    {"order_book_imbalance", py_fast_order_book_imbalance, METH_VARARGS, "Compute order book imbalance"},
    {"avellaneda_stoikov", py_fast_avellaneda_stoikov, METH_VARARGS, "Compute Avellaneda Stoikov quotes"},
    {"ewma_volatility", py_fast_ewma_volatility, METH_VARARGS, "Compute rolling EWMA return variance"},
    {"adverse_selection_check", py_fast_adverse_selection_check, METH_VARARGS, "Check for adverse selection / toxic order flow"},
    {"cross_arbitrage_spread", py_fast_cross_arbitrage_spread, METH_VARARGS, "Compute net cross-exchange arbitrage spread in bps"},
    {"zero_copy_vwap", py_fast_zero_copy_vwap, METH_VARARGS, "Zero-copy VWAP computation directly on buffer protocol memory"},
    {"vectorcall_spread", _PyCFunction_CAST(py_fast_vectorcall_spread), METH_FASTCALL, "PEP 590 Vectorcall spread calculation with stack-based args without tuple allocation"},
    {"vectorcall_vwap", _PyCFunction_CAST(py_fast_vectorcall_vwap), METH_FASTCALL, "PEP 590 Vectorcall zero-copy buffer VWAP directly via stack pointer"},
    {"is_immortal", py_fast_is_immortal, METH_VARARGS, "Inspect if PyObject refcount is marked immortal (PEP 683/3.13t free-threaded safe)"},
    {NULL, NULL, 0, NULL}
};

#ifdef Py_mod_gil
static struct PyModuleDef_Slot FastHftSlots[] = {
    {Py_mod_gil, Py_MOD_GIL_NOT_USED},
    {0, NULL}
};
#endif

static struct PyModuleDef fasthftmodule = {
    PyModuleDef_HEAD_INIT,
    "fast_hft",
    "High-Frequency Trading C-Extension Acceleration Module (Python 3.13t Free-Threaded Safe)",
    0,
    FastHftMethods,
#ifdef Py_mod_gil
    FastHftSlots,
#else
    NULL,
#endif
    NULL,
    NULL,
    NULL
};

PyMODINIT_FUNC PyInit_fast_hft(void) {
#ifdef Py_mod_gil
    return PyModuleDef_Init(&fasthftmodule);
#else
    return PyModule_Create(&fasthftmodule);
#endif
}
