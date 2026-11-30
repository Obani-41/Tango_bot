/**
 * Native Python C-Extension for Ultra-Fast HFT Operations.
 * Compiled directly with Python C-API for zero FFI boxing overhead.
 * Robust, cross-platform, multi-Python 3.10-3.13 compatible.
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

    const double res = mid - (inv * gamma * sigma_sq);
    const double bid = res - half_spread;
    const double ask = res + half_spread;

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

static PyMethodDef FastHftMethods[] = {
    {"micro_price", py_fast_micro_price, METH_VARARGS, "Compute queue-weighted micro price"},
    {"order_book_imbalance", py_fast_order_book_imbalance, METH_VARARGS, "Compute order book imbalance"},
    {"avellaneda_stoikov", py_fast_avellaneda_stoikov, METH_VARARGS, "Compute Avellaneda Stoikov quotes"},
    {"ewma_volatility", py_fast_ewma_volatility, METH_VARARGS, "Compute rolling EWMA return variance"},
    {"adverse_selection_check", py_fast_adverse_selection_check, METH_VARARGS, "Check for adverse selection / toxic order flow"},
    {"cross_arbitrage_spread", py_fast_cross_arbitrage_spread, METH_VARARGS, "Compute net cross-exchange arbitrage spread in bps"},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef fasthftmodule = {
    PyModuleDef_HEAD_INIT,
    "fast_hft",
    "High-Frequency Trading C-Extension Acceleration Module",
    -1,
    FastHftMethods,
    NULL,
    NULL,
    NULL,
    NULL
};

PyMODINIT_FUNC PyInit_fast_hft(void) {
    return PyModule_Create(&fasthftmodule);
}
