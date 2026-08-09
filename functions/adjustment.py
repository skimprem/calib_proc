import numpy as np
import pandas as pd
import statsmodels.api as sm



def to_minutes_since_start(series):
    t0 = series.min()
    return (series - t0).dt.total_seconds() / 60

def drift_fitting(stations, date_time, gravity, error, degree=2, model_type='WLS', anchor_station=None):

    times = to_minutes_since_start(pd.to_datetime(date_time))
    # Centered and scaled before raising to a power: raw minutes-since-start
    # powers (d_1, d_2, ...) are nearly collinear with each other over a
    # typical survey's duration and differ from each other by many orders
    # of magnitude, which makes the design matrix dangerously ill-conditioned
    # once degree >= 2 (SVD failing to converge, especially under RLM's
    # iterative reweighting). This is a reparameterization of the same
    # polynomial basis, so it doesn't change the fit's predictions/residuals
    # or the station-tie coefficients returned below -- only the numerics.
    times_scale = times.std() or 1.0
    times_normalized = (times - times.mean()) / times_scale

    time_design = pd.DataFrame()
    for power in range(1, degree + 1):
        time_design[f'd_{power}'] = times_normalized ** power

    endog = gravity
    # Floor at a tiny SD instead of dividing by exactly 0: a reading whose
    # SD rounds to 0.000 in the fixed 3-decimal CG-5 format is extremely
    # precise, not literally noise-free -- error**-2 on a true zero gives
    # inf, and inf * 0 (most one-hot station-dummy entries) turns into NaN,
    # which is what was corrupting the WLS/RLM design matrix.
    weights = np.maximum(np.asarray(error, dtype=float), 1e-4) ** -2

    unique_stations = pd.Index(pd.unique(stations))
    if unique_stations.empty:
        raise ValueError('No stations found in relative measurements.')

    if anchor_station is None:
        anchor_station = unique_stations[0]

    if anchor_station not in unique_stations:
        raise ValueError(
            f'Anchor station "{anchor_station}" is missing in relative measurements. '
            f'Available stations: {list(unique_stations)}'
        )

    ordered_stations = [anchor_station] + [station for station in unique_stations if station != anchor_station]
    station_categorical = pd.Categorical(stations, categories=ordered_stations, ordered=True)
    station_design = pd.get_dummies(station_categorical, dtype=float)
    # Keep index aligned with all other regressors (time terms and constant).
    station_design.index = stations.index
    tie_names = station_design.columns[1:]

    exog = pd.concat(
        [
            station_design.drop(station_design.columns[0], axis=1),
            time_design,
            pd.DataFrame(np.ones_like(endog), index=endog.index, columns=['c']),
        ],
        axis=1
    )

    # Fit on plain ndarrays, not the pandas Series/DataFrame directly: under
    # pandas 3.0 (Copy-on-Write always on), statsmodels' own pandas-aware
    # data handling ends up producing a weights/wexog array full of NaN/Inf
    # before the first iteration even though exog/endog themselves are
    # perfectly clean -- verified by comparing the two paths directly. The
    # column names are restored afterwards from exog.columns, in the same
    # order, to rebuild named params/bse Series for the tie_names lookup.
    exog_values = exog.to_numpy(dtype=float)
    endog_values = np.asarray(endog, dtype=float)

    match model_type:
        case 'WLS':
            model = sm.WLS(endog=endog_values, exog=exog_values, weights=np.asarray(weights, dtype=float))
        case 'OLS':
            model = sm.OLS(endog=endog_values, exog=exog_values)
        case 'RLM':
            model = sm.RLM(endog=endog_values, exog=exog_values)
        case _:
            raise ValueError(f"Unknown model type: {model_type}")

    fit = model.fit()

    fitted = fit.fittedvalues
    residuals = fit.resid
    params = pd.Series(fit.params, index=exog.columns)
    bse = pd.Series(fit.bse, index=exog.columns)

    return params[tie_names], bse[tie_names], fitted, residuals

def calibration_fitting(ties, ties_ste, refs, refs_ste, degree=None, model_type='WLS'):

    n_points = len(ties)

    if degree is None:
        degree = n_points - 1

    endog = refs
    design = pd.DataFrame()
    for deg in reversed(range(1, degree + 1)):
        design[f'deg_{deg}'] = ties ** deg

    # See the matching comment in drift_fitting -- fit on plain ndarrays,
    # then restore names from design.columns.
    design_values = design.to_numpy(dtype=float)
    endog_values = np.asarray(endog, dtype=float)

    match model_type:
        case 'WLS':
            # See the matching comment in drift_fitting -- floor instead of
            # dividing by exactly 0.
            weights = np.maximum(np.asarray(refs_ste, dtype=float), 1e-4) ** -2
            model = sm.WLS(endog=endog_values, exog=design_values, weights=weights)
        case 'OLS':
            model = sm.OLS(endog=endog_values, exog=design_values)
        case 'RLM':
            model = sm.RLM(endog=endog_values, exog=design_values)
        case _:
            raise ValueError(f"Unknown model type: {model_type}")

    fit = model.fit()
    params = pd.Series(fit.params, index=design.columns)
    bse = pd.Series(fit.bse, index=design.columns)

    return params, bse

def weighted_mean(values, ste):
    """
    Расчёт средневзвешенного значения и его стандартной ошибки.

    Параметры:
    - values: массив значений
    - ste: массив стандартных ошибок (той же длины)

    Возвращает:
    - mean: средневзвешенное значение
    - std_err: стандартная ошибка среднего
    """

    endog=np.array(values)

    weights = 1 / np.array(ste)**2

    model = sm.WLS(endog=endog, exog=np.ones_like(endog), weights=weights)

    fit = model.fit()

    mean = fit.params[0]
    std_err = fit.bse[0]

    return mean, std_err
