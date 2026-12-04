/** Copyright © 2019-2026 Université de Genève, LMU Munich - Faculty of Physics, IAP-CNRS/Sorbonne Université
 *
 * This library is free software; you can redistribute it and/or modify it under
 * the terms of the GNU Lesser General Public License as published by the Free
 * Software Foundation; either version 3.0 of the License, or (at your option)
 * any later version.
 *
 * This library is distributed in the hope that it will be useful, but WITHOUT
 * ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
 * FOR A PARTICULAR PURPOSE. See the GNU Lesser General Public License for more
 * details.
 *
 * You should have received a copy of the GNU Lesser General Public License
 * along with this library; if not, write to the Free Software Foundation, Inc.,
 * 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA
 */
#ifndef _SEIMPLEMENTATION_PLUGIN_SPREADMODEL_SPREADMODEL_H_
#define _SEIMPLEMENTATION_PLUGIN_SPREADMODEL_SPREADMODEL_H_

#include <utility>

#include "NdArray/NdArray.h"
#include "SEFramework/Property/Property.h"

namespace SourceXtractor {

/** Inverse-variance combination of valid per-frame spread measurements.
 * The error assumes independent frames; reduced chi-square diagnoses disagreement
 * without inflating the error or rejecting outliers. Undefined quantities are NaN.
 * The per-frame arrays follow measurement configuration order and retain NaN
 * entries for rejected frames.
 */
class SpreadModel : public Property {
public:
  using FrameArray = Euclid::NdArray::NdArray<double>;

  SpreadModel(double value, double error, unsigned int n_frames, double reduced_chi_squared,
              FrameArray per_frame, FrameArray per_frame_errors)
      : m_value(value), m_error(error), m_n_frames(n_frames), m_reduced_chi_squared(reduced_chi_squared),
        m_per_frame(std::move(per_frame)), m_per_frame_errors(std::move(per_frame_errors)) {}

  double getSpreadModel() const { return m_value; }
  double getSpreadModelError() const { return m_error; }
  unsigned int getNFrames() const { return m_n_frames; }
  double getReducedChiSquared() const { return m_reduced_chi_squared; }
  const FrameArray& getPerFrame() const { return m_per_frame; }
  const FrameArray& getPerFrameErrors() const { return m_per_frame_errors; }

private:
  double m_value;
  double m_error;
  unsigned int m_n_frames;
  double m_reduced_chi_squared;
  FrameArray m_per_frame;
  FrameArray m_per_frame_errors;
};

} // namespace SourceXtractor
#endif
