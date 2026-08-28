import math
import os
import sys

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)


class MLProbabilityModel:
    """
    Stage 1 ML Model: Fits a calibrated machine learning classifier (Logistic Regression or GBT)
    to output probabilities for CALL, PUT, and NO_TRADE.
    """

    def __init__(self, model_type: str = "logreg", calibrate: bool = True):
        self.model_type = model_type
        self.calibrate = calibrate
        self.pipeline = None
        self.classes_ = None

    def _build_pipeline(self):
        if self.model_type == "logreg":
            base_model = LogisticRegression(
                C=0.5,
                max_iter=1000,
                solver="lbfgs",
                class_weight="balanced",
            )
            pipe = Pipeline(
                [
                    ("imputer", SimpleImputer(strategy="median")),
                    ("scaler", StandardScaler()),
                    ("classifier", base_model),
                ]
            )
        elif self.model_type == "gbt":
            base_model = HistGradientBoostingClassifier(
                max_iter=80, max_depth=3, learning_rate=0.05, l2_regularization=1.0, random_state=42
            )
            pipe = Pipeline(
                [("imputer", SimpleImputer(strategy="median")), ("classifier", base_model)]
            )
        else:
            raise ValueError(f"Unknown model_type: {self.model_type}")

        if self.calibrate:
            # CalibratedClassifierCV using 3-fold cross-validation inside training set
            calibrated_model = CalibratedClassifierCV(estimator=pipe, method="sigmoid", cv=3)
            return calibrated_model
        return pipe

    def fit(self, X: np.ndarray, y: np.ndarray):
        """
        Fits the ML classifier on feature matrix X and target labels y.
        """
        X_arr = np.asarray(X, dtype=float)
        y_arr = np.asarray(y, dtype=str)
        self.pipeline = self._build_pipeline()
        self.pipeline.fit(X_arr, y_arr)
        self.classes_ = self.pipeline.classes_
        return self

    def predict_proba(self, X: np.ndarray) -> pd.DataFrame:
        """
        Returns calibrated class probabilities as a DataFrame columns matching self.classes_.
        """
        if self.pipeline is None:
            raise RuntimeError("MLProbabilityModel must be fit before calling predict_proba.")
        probs = self.pipeline.predict_proba(X)
        return pd.DataFrame(probs, columns=self.classes_)


class BayesianPatternModel:
    """
    Stage 2 Bayesian Model: Maintains Beta distribution posteriors for directional sequence patterns
    with exponential decay factor lambda for recent regime adaptation.
    """

    def __init__(
        self, alpha_prior: float = 8.0, beta_prior: float = 8.0, decay_factor: float = 0.98
    ):
        self.alpha_prior = alpha_prior
        self.beta_prior = beta_prior
        self.decay_factor = decay_factor
        # Storage: pattern_key -> {'alpha': float, 'beta': float}
        self.patterns: dict[str, dict[str, float]] = {}

    def _get_key(self, pattern: tuple) -> str:
        return "_".join(map(str, pattern))

    def update(self, pattern: tuple, is_call_outcome: bool):
        """
        Updates the Beta posterior for a given pattern sequence, applying exponential decay to prior counts.
        """
        key = self._get_key(pattern)
        if key not in self.patterns:
            self.patterns[key] = {"success": 0.0, "fail": 0.0}

        # Apply exponential decay to past observations
        self.patterns[key]["success"] *= self.decay_factor
        self.patterns[key]["fail"] *= self.decay_factor

        # Add new observation
        if is_call_outcome:
            self.patterns[key]["success"] += 1.0
        else:
            self.patterns[key]["fail"] += 1.0

    def get_posterior(self, pattern: tuple) -> tuple[float, float, float]:
        """
        Computes the Beta posterior mean and 95% credible interval [lower_bound, upper_bound] for CALL probability.
        """
        key = self._get_key(pattern)
        if key not in self.patterns:
            a = self.alpha_prior
            b = self.beta_prior
        else:
            a = self.alpha_prior + self.patterns[key]["success"]
            b = self.beta_prior + self.patterns[key]["fail"]

        mean = a / (a + b)
        variance = (a * b) / (((a + b) ** 2) * (a + b + 1.0))
        std_dev = math.sqrt(variance)

        # 95% Credible Interval approximation (mean +/- 1.96 * std_dev), clipped to [0, 1]
        lower_bound = max(0.0, mean - 1.96 * std_dev)
        upper_bound = min(1.0, mean + 1.96 * std_dev)

        return mean, lower_bound, upper_bound


class LogitFusionModel:
    """
    Combines ML probability p_ml and Bayesian reliability posterior E[q] in logit space.
    logit(p_final) = w * logit(p_ml) + (1-w) * logit(E[q])
    """

    def __init__(self, weight_ml: float = 0.5):
        self.weight_ml = weight_ml

    @staticmethod
    def _logit(p: float, eps: float = 1e-5) -> float:
        p_clipped = np.clip(p, eps, 1.0 - eps)
        return float(np.log(p_clipped / (1.0 - p_clipped)))

    @staticmethod
    def _sigmoid(z: float) -> float:
        return float(1.0 / (1.0 + np.exp(-z)))

    def fuse(self, p_ml_call: float, p_bayes_call: float) -> float:
        """
        Fuses ML CALL probability and Bayesian CALL probability into a final calibrated probability score.
        """
        logit_ml = self._logit(p_ml_call)
        logit_bayes = self._logit(p_bayes_call)

        logit_final = (self.weight_ml * logit_ml) + ((1.0 - self.weight_ml) * logit_bayes)
        return self._sigmoid(logit_final)
