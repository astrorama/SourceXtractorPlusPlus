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
#include "SEImplementation/Plugin/SpreadModel/SpreadModel.h"
#include "SEImplementation/Plugin/SpreadModel/SpreadModelPerFrame.h"
#include "SEImplementation/Plugin/SpreadModel/SpreadModelPerFrameTask.h"
#include "SEImplementation/Plugin/SpreadModel/SpreadModelTask.h"
#include "SEImplementation/Plugin/SpreadModel/SpreadModelTaskFactory.h"
#include "SEImplementation/Configuration/DetectionFrameConfig.h"
#include "SEImplementation/Configuration/MeasurementImageConfig.h"
#include "SEImplementation/Configuration/LegacyModelFittingConfig.h"
#include "SEImplementation/Configuration/SamplingConfig.h"


namespace SourceXtractor {

std::shared_ptr<Task> SpreadModelTaskFactory::createTask(const PropertyId& property_id) const {
  if (property_id.getTypeId() == typeid(SpreadModelPerFrame) &&
      m_should_renormalize.count(property_id.getIndex()) != 0) {
    return std::make_shared<SpreadModelPerFrameTask>(property_id.getIndex(), m_measurement_frames,
        m_max_iterations, m_least_squares_engine,
        m_scale_factor, m_max_fit_size, m_should_renormalize, m_no_detection_image);
  }

  if (property_id == PropertyId::create<SpreadModel>()) {
    return std::make_shared<SpreadModelTask>(m_measurement_frames);
  }

  return nullptr;
}

void SpreadModelTaskFactory::reportConfigDependencies(Euclid::Configuration::ConfigManager& manager) const {
  manager.registerConfiguration<DetectionFrameConfig>();
  manager.registerConfiguration<MeasurementImageConfig>();
  manager.registerConfiguration<LegacyModelFittingConfig>();
  manager.registerConfiguration<SamplingConfig>();
}

void SpreadModelTaskFactory::configure(Euclid::Configuration::ConfigManager& manager) {
  m_no_detection_image = manager.getConfiguration<DetectionFrameConfig>().getDetectionFrames().empty();
  auto& measurement_config = manager.getConfiguration<MeasurementImageConfig>();
  for (auto& image_info : measurement_config.getImageInfos()) {
    m_measurement_frames.push_back(image_info.m_id);
    m_should_renormalize[image_info.m_id] = image_info.m_psf_renormalize;
  }

  auto& model_fitting_config = manager.getConfiguration<LegacyModelFittingConfig>();
  m_max_iterations = model_fitting_config.getMaxIterations();
  m_least_squares_engine = model_fitting_config.getLeastSquaresEngine();

  auto& sampling_config = manager.getConfiguration<SamplingConfig>();
  m_scale_factor = sampling_config.getScaleFactor();
  m_max_fit_size = sampling_config.getMaxFitSize();
}

}
