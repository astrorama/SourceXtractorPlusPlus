/** Copyright © 2019 Université de Genève, LMU Munich - Faculty of Physics, IAP-CNRS/Sorbonne Université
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


#include "SEFramework/Image/ImageFileReader.h"
#include "SEImplementation/PythonConfig/PyImageFile.h"


namespace SourceXtractor {

PyImageFile::PyImageFile(const std::string& filename) : m_filename(filename) {
  // Fail here rather than on first use, so a bad filename in a configuration
  // script is reported where the script named it
  ImageFileReader::create(filename);
}


std::string PyImageFile::getFormat() const {
  return ImageFileReader::create(m_filename)->getFormat();
}


std::vector<std::string> PyImageFile::getImageNames() const {
  return ImageFileReader::create(m_filename)->getImageNames();
}


std::shared_ptr<ImageSource> PyImageFile::openImage(const ImageSelector& selector) const {
  auto reader = ImageFileReader::create(m_filename);

  if (selector.isName()) {
    return reader->get(selector.getName());
  }

  if (selector.isIndex()) {
    return reader->get(selector.getIndex());
  }

  return reader->get();
}


std::shared_ptr<const Metadata> PyImageFile::getMetadata(const ImageSelector& selector) const {
  return openImage(selector)->getMetadata();
}


Dimensions PyImageFile::getDimensions(const ImageSelector& selector) const {
  auto source = openImage(selector);
  return {source->getWidth(), source->getHeight(), source->getDepth()};
}

}  // namespace SourceXtractor
