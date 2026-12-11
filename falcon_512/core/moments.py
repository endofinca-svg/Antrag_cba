import numpy as np

from scipy.special import logsumexp

VALUES=np.arange(-128,128)

def _integer_moments(log_integer, precision, natural_mean):
    log_weight = (log_integer + natural_mean[:, None] * VALUES[None, :]
                  - .5 * precision * VALUES[None, :] ** 2)
    weights = np.exp(log_weight - logsumexp(log_weight, axis=1)[:, None])
    mean = weights @ VALUES
    variance = np.sum(weights * (VALUES[None, :] - mean[:, None]) ** 2, axis=1)
    mode = VALUES[log_weight.argmax(axis=1)]
    return mean, variance, mode

def _fourier_moments(nodes, within_variance, log_measure, precision, natural_mean):
    prior_variance = 1 / precision
    prior_mean = natural_mean / precision
    total_variance = prior_variance + within_variance
    delta = nodes - prior_mean[:, None]
    log_weight = (log_measure - .5 * np.log(total_variance)
                  - .5 * delta ** 2 / total_variance)
    weights = np.exp(log_weight - logsumexp(log_weight, axis=1)[:, None])
    # Product of the external Gaussian and each quadrature component.
    component_mean = prior_mean[:, None] + prior_variance * delta / total_variance
    component_variance = prior_variance * within_variance / total_variance
    mean = np.sum(weights * component_mean, axis=1)
    variance = np.sum(weights * (component_variance
                       + (component_mean - mean[:, None]) ** 2), axis=1)
    return mean, variance

def _extrinsic(mean, variance, incoming_precision, incoming_natural):
    # A scalar divergence/variance matches the isotropic EC approximation.
    matched_variance = max(float(np.mean(variance)), 1e-10)
    outgoing_precision = 1 / matched_variance - incoming_precision
    if outgoing_precision <= 1e-8 or not np.isfinite(outgoing_precision):
        return None
    outgoing_natural = mean / matched_variance - incoming_natural
    # Cap information while preserving the proposed Gaussian mean.
    if outgoing_precision > 1e8:
        outgoing_natural *= 1e8 / outgoing_precision
        outgoing_precision = 1e8
    return outgoing_precision, outgoing_natural
