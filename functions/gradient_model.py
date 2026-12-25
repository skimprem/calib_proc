'''
Harmonic models of the gravity field above a pillar (gravity_gradient JSON).

A model file (format "gravity_gradient.harmonic/1", written by the
gravity_gradient package) describes

    dg(x, y, z) - dg(ref) = sum_j c_j * (P_j(x, y, z) - P_j(ref)),   µGal,

with P_j homogeneous harmonic polynomials named by their expression, in the
local pillar frame (metres, z up from the pillar plane). The file carries the
coefficients c_j and their covariance, so differences of g between any two
points over the pillar and their standard uncertainty can be evaluated here
without the gravity_gradient package.

Used for
  * the transfer of the absolute value from h_eff to the meter height over the
    mark centre (instead of the quadratic a, b model), and
  * the reduction of readings taken off the mark centre (meters set up around
    the mark) to the centre: corr = g(0, 0, z) - g(x, y, z).
'''

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger('calib_proc.gradient_model')

JSON_FORMAT = 'gravity_gradient.harmonic/1'

# Solid harmonics of degree 1..3, as named in gravity_gradient.harmonic
TERMS = {
    'x': lambda x, y, z: x,
    'y': lambda x, y, z: y,
    'z': lambda x, y, z: z,
    'xy': lambda x, y, z: x * y,
    'xz': lambda x, y, z: x * z,
    'yz': lambda x, y, z: y * z,
    'x2-y2': lambda x, y, z: x**2 - y**2,
    '2z2-x2-y2': lambda x, y, z: 2 * z**2 - x**2 - y**2,
    'z(2z2-3x2-3y2)': lambda x, y, z: 2 * z**3 - 3 * (x**2 + y**2) * z,
    'x(4z2-x2-y2)': lambda x, y, z: x * (4 * z**2 - x**2 - y**2),
    'y(4z2-x2-y2)': lambda x, y, z: y * (4 * z**2 - x**2 - y**2),
    'z(x2-y2)': lambda x, y, z: z * (x**2 - y**2),
    'xyz': lambda x, y, z: x * y * z,
    'x(x2-3y2)': lambda x, y, z: x**3 - 3 * x * y**2,
    'y(3x2-y2)': lambda x, y, z: 3 * x**2 * y - y**3,
}


class PillarModel:
    '''Harmonic field model of one pillar.'''

    def __init__(self, data, source=''):
        if data.get('format') != JSON_FORMAT:
            raise ValueError(f'{source}: unsupported model format {data.get("format")!r}')
        model = data['model']
        self.names = [t['name'] for t in model['terms']]
        unknown = [n for n in self.names if n not in TERMS]
        if unknown:
            raise ValueError(f'{source}: unknown harmonic terms {unknown}')
        self.coef = np.asarray(model['coefficients'], dtype=float)
        self.cov = np.asarray(model['covariance'], dtype=float)
        self.station = data.get('station', '')
        self.source = str(source)

    @classmethod
    def from_json(cls, path):
        path = Path(path)
        return cls(json.loads(path.read_text(encoding='utf-8')), source=path)

    def _basis(self, points):
        p = np.atleast_2d(np.asarray(points, dtype=float))
        x, y, z = p[:, 0], p[:, 1], p[:, 2]
        return np.column_stack([TERMS[n](x, y, z) for n in self.names])

    def difference(self, points, ref):
        '''g(points) - g(ref) and its standard uncertainty, µGal.'''
        ref = np.broadcast_to(np.asarray(ref, dtype=float), np.atleast_2d(points).shape)
        d = self._basis(points) - self._basis(ref)
        value = d @ self.coef
        std = np.sqrt(np.einsum('ij,jk,ik->i', d, self.cov, d))
        return value, std


def load_models(items):
    '''
    Load pillar models.

    Each item is "STATION=path.json", a path to a JSON file (the station code is
    the file stem) or a directory (all *.json files in it, stem = station code).
    Returns {station code: PillarModel}.
    '''
    models = {}
    for item in items:
        station, sep, path = str(item).partition('=')
        if not sep:
            station, path = None, item
        path = Path(path)
        files = sorted(path.glob('*.json')) if path.is_dir() else [path]
        for f in files:
            code = station if station is not None else f.stem
            models[code] = PillarModel.from_json(f)
            logger.info('Pillar model for station %s: %s (%s)', code, f, models[code].station)
    return models


def reduce_reference(absolute, models, reduce_height):
    '''
    Transfer g from h_eff to reduce_height over the mark centre with the pillar
    models, for the stations that have one (others keep the a, b or transfer
    column result). Updates gravity_reduce, ste_reduce, diff, ste_diff.
    '''
    absolute = absolute.copy()
    for i, row in absolute.iterrows():
        model = models.get(row['Station'])
        if model is None:
            continue
        shift, shift_ste = model.difference([[0.0, 0.0, reduce_height]], [0.0, 0.0, row['h_eff']])
        absolute.at[i, 'gravity_reduce'] = row['gravity_eff'] + shift[0]
        absolute.at[i, 'ste_reduce'] = float(np.hypot(row['ste_eff'], shift_ste[0]))
        logger.info('Station %s: transfer %.3f -> %.3f m from pillar model: %.2f(%.2f) µGal',
                    row['Station'], row['h_eff'], reduce_height, shift[0], shift_ste[0])
    absolute['diff'] = absolute['gravity_reduce'] - absolute['gravity_reduce'].iloc[0]
    absolute['ste_diff'] = np.sqrt(absolute['ste_reduce']**2 + absolute['ste_reduce'].iloc[0]**2)
    return absolute


def load_positions(path):
    '''
    Positions of the meters on the pillars: CSV with columns Station, meter and
    either x, y (m, pillar frame) or r (m) and azimuth (degrees from the x axis
    towards y); optional z (m) overrides the recorded instrument height.
    "meter" is matched against the end of the instrument serial number.
    Optional start, end (instrument time, e.g. "2025-07-06 15:00") restrict a row
    to the readings within that interval, so that a meter set up at different
    places on different visits of one station can be given one row per visit.
    '''
    pos = pd.read_csv(path, dtype={'Station': str, 'meter': str})
    if {'x', 'y'} <= set(pos.columns):
        pass
    elif {'r', 'azimuth'} <= set(pos.columns):
        a = np.radians(pos['azimuth'].astype(float))
        pos['x'] = pos['r'].astype(float) * np.cos(a)
        pos['y'] = pos['r'].astype(float) * np.sin(a)
    else:
        raise ValueError(f'{path}: positions need columns x, y or r, azimuth')
    return pos


def _meter_matches(serial, meter):
    return str(serial).lstrip('0').endswith(str(meter).lstrip('0'))


def reduce_positions(relative, models, positions):
    '''
    Reduce readings taken at (x, y, z) to the mark centre (0, 0, z):
    CorrGrav += [g(0, 0, z) - g(x, y, z)] / 1000 (mGal). z is the recorded
    instrument height unless the positions file gives one. Adds the columns
    PosCorr and PosCorrStd (µGal).
    '''
    relative = relative.copy()
    relative['PosCorr'] = 0.0
    relative['PosCorrStd'] = 0.0
    for _, p in positions.iterrows():
        model = models.get(p['Station'])
        if model is None:
            raise ValueError(f'No pillar model for station {p["Station"]} given in positions')
        sel = (relative['Station'] == p['Station']) & relative['Instrument Serial Number'].map(
            lambda s: _meter_matches(s, p['meter']))
        when = None
        for col, op in (('start', 'ge'), ('end', 'le')):
            if col in positions.columns and pd.notna(p.get(col)) and str(p[col]).strip():
                if when is None:
                    when = pd.to_datetime(relative['Date Time'])
                sel &= getattr(when, op)(pd.Timestamp(p[col]))
        if not sel.any():
            logger.warning('Positions: no readings of meter %s at station %s', p['meter'], p['Station'])
            continue
        if 'z' in positions.columns and pd.notna(p.get('z')):
            z = np.full(sel.sum(), float(p['z']))
        else:
            z = relative.loc[sel, 'InstrHeight'].astype(float).to_numpy()
        pts = np.column_stack([np.full_like(z, p['x']), np.full_like(z, p['y']), z])
        centre = np.column_stack([np.zeros_like(z), np.zeros_like(z), z])
        g_pos, _ = model.difference(pts, [0.0, 0.0, 0.0])
        g_cen, _ = model.difference(centre, [0.0, 0.0, 0.0])
        _, std = model.difference(centre, pts[0])
        corr = g_cen - g_pos
        relative.loc[sel, 'PosCorr'] = corr
        relative.loc[sel, 'PosCorrStd'] = float(std[0])
        relative.loc[sel, 'CorrGrav'] = relative.loc[sel, 'CorrGrav'].astype(float) + corr / 1000.0
        logger.info('Station %s, meter %s at (%.3f, %.3f) m: reduction to centre %.2f(%.2f) µGal',
                    p['Station'], p['meter'], p['x'], p['y'], corr.mean(), std[0])
    return relative
