"""
Binary Machine Learning, Bayesian, and Logit Fusion Models
for Same-Day (T) Options Prediction Engine.
"""

import math

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

try:
    from scipy.stats import beta as beta_dist

    HAS_SCIPY = True
except ImportError:
    HAS_SCIPY = False


def extract_pattern_key(
    index_name: str, vix_level: float, baseline_direction: str, shifts: dict[str, float]
) -> tuple[str, str, str, str]:
    """
    Constructs the 4-tuple key for the SameDayBayesianModel:
    (index_name, volatility_regime, baseline_direction, macro_agreement_bucket)
    """
    # 1. Volatility Regime
    if np.isnan(vix_level) or vix_level <= 0:
        vol_regime = "normal"
    elif vix_level < 14.0:
        vol_regime = "low"
    elif vix_level <= 20.0:
        vol_regime = "normal"
    else:
        vol_regime = "high"

    # 2. Baseline Direction Normalization
    base_dir = str(baseline_direction).upper()
    if "CALL" in base_dir or "UP" in base_dir:
        b_dir = "CALL"
    elif "PUT" in base_dir or "DOWN" in base_dir:
        b_dir = "PUT"
    else:
        b_dir = "UNDECIDED"

    # 3. Macro Agreement Bucket
    # Count positive macro/factor shifts
    pos_count = 0
    macro_keys = [
        "NASDAQ Overnight",
        "US Bond Yields",
        "Crude Oil Price",
        "Hang Seng Overnight",
        "FII Net Daily Change",
        "Prev Close Change",
    ]
    for mk in macro_keys:
        val = shifts.get(mk, 0.0)
        if not np.isnan(val) and val > 0:
            pos_count += 1

    if pos_count <= 2:
        macro_bucket = "weak"
    elif pos_count <= 4:
        macro_bucket = "moderate"
    else:
        macro_bucket = "strong"

    return (index_name, vol_regime, b_dir, macro_bucket)


class SameDayMLModel:
    """
    Stage 1 Calibrated Binary Classifier (Logistic Regression) for Same-Day T Option Predictions.
    Predicts probability distribution over binary target: ['CALL', 'PUT'].
    """

    def __init__(self, c_reg: float = 0.5, calibrate: bool = True):
        self.c_reg = c_reg
        self.calibrate = calibrate
        self.pipeline = None
        self.classes_ = np.array(["CALL", "PUT"])

    def _build_pipeline(self):
        base_model = LogisticRegression(C=self.c_reg, max_iter=1000, solver="lbfgs")
        pipe = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("classifier", base_model),
            ]
        )
        if self.calibrate:
            return CalibratedClassifierCV(estimator=pipe, method="sigmoid", cv=3)
        return pipe

    def fit(self, X: np.ndarray, y: np.ndarray):
        """
        Fits the binary classifier on feature matrix X and targets y ("CALL"/"PUT").
        """
        X_arr = np.asarray(X, dtype=float)
        y_arr = np.asarray(y, dtype=str)

        unique_classes = np.unique(y_arr)
        if len(unique_classes) < 2:
            # Fallback if training batch has only 1 class
            self.pipeline = None
            self.classes_ = unique_classes
            return self

        self.pipeline = self._build_pipeline()
        self.pipeline.fit(X_arr, y_arr)
        self.classes_ = self.pipeline.classes_
        return self

    def predict_proba(self, X: np.ndarray) -> pd.DataFrame:
        """
        Returns calibrated class probabilities as a DataFrame with columns ['CALL', 'PUT'].
        """
        X_arr = np.asarray(X, dtype=float)
        if X_arr.ndim == 1:
            X_arr = X_arr.reshape(1, -1)

        if self.pipeline is None:
            # Fallback uniform / default prediction
            n_samples = len(X_arr)
            probs = np.full((n_samples, 2), 0.5)
            return pd.DataFrame(probs, columns=["CALL", "PUT"])

        probs = self.pipeline.predict_proba(X_arr)
        df_probs = pd.DataFrame(probs, columns=self.classes_)

        # Ensure both 'CALL' and 'PUT' columns exist
        for col in ["CALL", "PUT"]:
            if col not in df_probs.columns:
                df_probs[col] = 0.0

        return df_probs[["CALL", "PUT"]]


class SameDayBayesianModel:
    """
    Stage 2 Bayesian Pattern Model with Exponential Decay.
    Maintains Beta posteriors over (index, vol_regime, baseline_dir, macro_bucket) tuples.
    """

    def __init__(
        self, alpha_prior: float = 5.0, beta_prior: float = 5.0, decay_factor: float = 0.97
    ):
        self.alpha_prior = alpha_prior
        self.beta_prior = beta_prior
        self.decay_factor = decay_factor
        # Key string -> {'success': float (CALL counts), 'fail': float (PUT counts)}
        self.patterns: dict[str, dict[str, float]] = {}

    def _get_key_str(self, pattern: tuple[str, str, str, str]) -> str:
        return "_".join(map(str, pattern))

    def update(self, pattern: tuple[str, str, str, str], is_call_outcome: bool):
        """
        Updates Beta posterior counts for the given pattern tuple, applying decay to past counts.
        """
        key = self._get_key_str(pattern)
        if key not in self.patterns:
            self.patterns[key] = {"success": 0.0, "fail": 0.0}

        # Apply exponential decay factor
        self.patterns[key]["success"] *= self.decay_factor
        self.patterns[key]["fail"] *= self.decay_factor

        if is_call_outcome:
            self.patterns[key]["success"] += 1.0
        else:
            self.patterns[key]["fail"] += 1.0

    def get_posterior(self, pattern: tuple[str, str, str, str]) -> dict[str, float]:
        """
        Computes the Beta posterior mean, 95% credible interval, and effective sample size.
        Returns:
            dict with keys: 'p_bayes_call', 'ci_lower', 'ci_upper', 'n_eff'
        """
        key = self._get_key_str(pattern)
        succ = self.patterns[key]["success"] if key in self.patterns else 0.0
        fail = self.patterns[key]["fail"] if key in self.patterns else 0.0

        a = self.alpha_prior + succ
        b = self.beta_prior + fail

        p_mean = a / (a + b)
        n_eff = succ + fail

        if HAS_SCIPY:
            ci_lower = float(beta_dist.ppf(0.025, a, b))
            ci_upper = float(beta_dist.ppf(0.975, a, b))
        else:
            # Normal approximation fallback for Beta distribution
            var = (a * b) / ((a + b) ** 2 * (a + b + 1))
            std = math.sqrt(var)
            ci_lower = max(0.0, p_mean - 1.96 * std)
            ci_upper = min(1.0, p_mean + 1.96 * std)

        return {"p_bayes_call": p_mean, "ci_lower": ci_lower, "ci_upper": ci_upper, "n_eff": n_eff}


class SameDayFusionModel:
    """
    Stage 3 Logit-Space Fusion Model.
    Combines ML probability and Bayesian posterior probability in logit space:
    logit(p_fused) = w * logit(p_ml) + (1 - w) * logit(p_bayes)
    """

    def __init__(self, weight_ml: float = 0.6):
        self.weight_ml = weight_ml

    @staticmethod
    def _logit(p: float, eps: float = 1e-5) -> float:
        p_clamped = max(eps, min(1.0 - eps, p))
        return math.log(p_clamped / (1.0 - p_clamped))

    @staticmethod
    def _sigmoid(x: float) -> float:
        return 1.0 / (1.0 + math.exp(-x))

    def fuse(self, p_ml_call: float, p_bayes_call: float) -> dict[str, float]:
        """
        Fuses ML and Bayesian CALL probabilities.
        Returns dict with 'p_call' and 'p_put'.
        """
        logit_ml = self._logit(p_ml_call)
        logit_bayes = self._logit(p_bayes_call)

        fused_logit = self.weight_ml * logit_ml + (1.0 - self.weight_ml) * logit_bayes
        p_call = self._sigmoid(fused_logit)
        p_put = 1.0 - p_call

        return {"p_call": p_call, "p_put": p_put}
