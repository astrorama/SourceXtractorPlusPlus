/**
 * Copyright © 2019-2022 Université de Genève, LMU Munich - Faculty of Physics, IAP-CNRS/Sorbonne Université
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
/*
 * FitsImageSource.h
 *
 *  Created on: Feb 21, 2018
 *      Author: mschefer
 */

#ifndef _SEFRAMEWORK_IMAGE_FITSIMAGESOURCE_H_
#define _SEFRAMEWORK_IMAGE_FITSIMAGESOURCE_H_

#include <memory>
#include <vector>
#include <map>

#include <boost/lexical_cast.hpp>

#include <ElementsKernel/Exception.h>

#include "FilePool/FileManager.h"
#include "SEFramework/CoordinateSystem/CoordinateSystem.h"
#include "SEFramework/Image/ImageSource.h"
#include "SEFramework/FITS/FitsFile.h"
#include "SEUtils/VariantCast.h"


namespace SourceXtractor {

using Euclid::FilePool::FileManager;
using Euclid::FilePool::FileHandler;

class FitsImageSource : public ImageSource, public std::enable_shared_from_this<ImageSource> {
public:
  /**
   * Exception thrown when opening the file with or switching to an HDU that does not
   * exist.
   */
  class UnknownHduException : public Elements::Exception {};

  static std::shared_ptr<FileManager> getFileManager(unsigned int max_open_files = 500);

  /**
   * Exception thrown when opening the file with or switching to an HDU that does not contain
   * an image array.
   */
  class InvalidHduTypeException : public Elements::Exception {};

  /**
   * Constructor
   * @param filename
   *    Path to the FITS file
   * @param hdu_number
   *    HDU number. If <= 0, the constructor will use the first HDU containing an image
   * @param manager
   */
  explicit FitsImageSource(const std::string& filename, int hdu_number = 0,
                  ImageTile::ImageType image_type = ImageTile::AutoType,
                  std::shared_ptr<FileManager> manager = getFileManager()) :
    FitsImageSource(filename, hdu_number, std::nullopt, image_type, std::move(manager)) {}

  explicit FitsImageSource(const std::string& filename, const std::string& extname,
                  ImageTile::ImageType image_type = ImageTile::AutoType,
                  std::shared_ptr<FileManager> manager = getFileManager()) :
    FitsImageSource(filename, 0, extname, image_type, std::move(manager)) {}

  FitsImageSource(const std::string& filename, int width, int height,
                  ImageTile::ImageType image_type,
                  const std::shared_ptr<CoordinateSystem> coord_system = nullptr,
                  bool append = false,
                  bool empty_primary = false,
                  std::shared_ptr<FileManager> manager = getFileManager());

  virtual ~FitsImageSource() = default;

  std::string getRepr() const override {
    return m_filename;
  }

  /// Returns the width of the image in pixels
  int getWidth() const override {
    return m_width;
  }

  /// Returns the height of the image in pixels
  int getHeight() const override {
    return m_height;
  }

  /// Returns the number of layers of a data cube (NAXIS = 3, even with one layer), or 0 if this is not one
  int getDepth() const override {
    return m_depth;
  }

  /**
   * Select a zero-based cube layer; throws if it is outside [0, getDepth()).
   * A two-dimensional image accepts only layer 0, its one plane.
   * Select the layer before creating buffered views: their cache keys do not include the layer.
   */
  void setLayer(int layer) override;

  std::shared_ptr<ImageTile> getImageTile(int x, int y, int width, int height) const override;

  void saveTile(ImageTile& tile) override;

  template<typename TT>
  bool readFitsKeyword(const std::string& header_keyword, TT& out_value) const {
    auto value = getMetadata()->getAs<TT>(header_keyword);
    if (value) {
      out_value = *value;
      return true;
    }
    return false;
  }

  int getHDU() const {
    return m_hdu_number;
  }

  ImageTile::ImageType getType() const override {
    return m_image_type;
  }

  std::unique_ptr<std::vector<char>> getFitsHeaders(int& number_of_records) const;

  std::shared_ptr<CoordinateSystem> getCoordinateSystem() const override;

  std::shared_ptr<const Metadata> getMetadata() const override;

  void setMetadata(const std::string& key, const MetadataEntry& value) override;

private:
  FitsImageSource(const std::string& filename, int hdu_number,
                  std::optional<std::string> extname,
                  ImageTile::ImageType image_type,
                  std::shared_ptr<FileManager> manager);
  void switchHdu(fitsfile *fptr, int hdu_number) const;
  void switchHdu(fitsfile *fptr, const std::string& extname) const;

  int getDataType() const;

  int getImageType() const;

  std::string m_filename;
  std::shared_ptr<FileManager> m_file_manager;
  std::shared_ptr<FileHandler> m_handler;

  int m_hdu_number;

  int m_width;
  int m_height;
  int m_depth = 0;
  ImageTile::ImageType m_image_type;

  int m_current_layer = 0;

  static std::shared_ptr<FileManager> s_file_manager;
};

}


#endif /* _SEFRAMEWORK_IMAGE_FITSIMAGESOURCE_H_ */
