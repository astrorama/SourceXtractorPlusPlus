Spread model
============

Request ``SpreadModel`` in ``output-properties`` to write the combined spread
measurement and its per-frame details. The spread and its uncertainty are
dimensionless.

The catalog contains the following columns in order.

- ``spread_model`` is the inverse-variance weighted mean over valid frames.
- ``spread_model_err`` is the uncertainty on the combined spread, assuming
  independent frame measurements.
- ``spread_model_nframes`` counts the frames used in the combination.
- ``spread_model_reduced_chi_squared`` measures agreement between the
  contributing frames. It is NaN when fewer than two frames contribute.
- ``spread_model_per_frame`` contains one spread measurement per frame.
- ``spread_model_per_frame_err`` contains one spread uncertainty per frame.

Both vector columns follow measurement configuration order. Invalid frames
retain their positions and have NaN in both vectors. When no frames contribute,
the combined spread and its uncertainty are NaN.

Without a detection image, use ``segmentation-algorithm=ASSOC`` and an association
catalog with ``assoc-coord-type=WORLD``. Configure the measurement images and
their PSFs. SpreadModel starts each fit at the catalog position and estimates
its initial flux from the local PSF and usable pixels in that measurement
frame. The fit then refines both position and flux. The catalog only needs
RA and Dec for SpreadModel.
