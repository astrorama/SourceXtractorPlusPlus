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
 * FitsImageSource.cpp
 *
 *  Created on: Mar 21, 2018
 *      Author: mschefer
 */

#include "SEFramework/FITS/FitsImageSource.h"

#include "SEFramework/CoordinateSystem/WCS.h"
#include "SEFramework/FITS/FitsFile.h"
#include "SEFramework/FITS/FitsWcsSerializable.h"
#include "SEUtils/VariantCast.h"
#include <AlexandriaKernel/memory_tools.h>
#include <FilePool/LRUFileManager.h>
#include <ElementsKernel/Exception.h>
#include "ElementsKernel/Logging.h"
#include <boost/algorithm/string/case_conv.hpp>
#include <boost/algorithm/string/trim.hpp>
#include <boost/filesystem/operations.hpp>
#include <boost/filesystem/path.hpp>
#include <boost/regex.hpp>
#include <algorithm>
#include <iomanip>
#include <string>

namespace SourceXtractor {

static Elements::Logging logger = Elements::Logging::getLogger("FitsFile");


using Euclid::make_unique;

namespace {

ImageTile::ImageType convertImageType(int bitpix) {
  ImageTile::ImageType image_type;

  switch (bitpix) {
  case FLOAT_IMG:
    image_type = ImageTile::FloatImage;
    break;
  case DOUBLE_IMG:
    image_type = ImageTile::DoubleImage;
    break;
  case LONG_IMG:
    image_type = ImageTile::IntImage;
    break;
  case ULONG_IMG:
    image_type = ImageTile::UIntImage;
    break;
  case LONGLONG_IMG:
    image_type = ImageTile::LongLongImage;
    break;
  default:
    throw FitsImageSource::InvalidHduTypeException() << "Unsupported FITS image type: " << bitpix;
  }

  return image_type;
}

}

FitsImageSource::FitsImageSource(const std::string& filename, int hdu_number,
                                 std::optional<std::string> extname,
                                 ImageTile::ImageType image_type,
                                 std::shared_ptr<FileManager> manager)
    : m_filename(filename)
    , m_file_manager(std::move(manager))
    , m_handler(m_file_manager->getFileHandler(filename))
    , m_hdu_number(hdu_number) {
  int status = 0;
  int bitpix, naxis;
  long naxes[3] = {1, 1, 1};

  auto acc = m_handler->getAccessor<FitsFile>();
  auto fptr = acc->m_fd.getFitsFilePtr();

  if (m_hdu_number <= 0 && !extname) {
    if (fits_get_hdu_num(fptr, &m_hdu_number) < 0) {
      throw UnknownHduException() << "Can't get the active HDU from the FITS file: " << filename;
    }
  } else if (extname) {
    switchHdu(fptr, *extname);
    if (fits_get_hdu_num(fptr, &m_hdu_number) < 0) {
      throw UnknownHduException() << "Can't get the active HDU from the FITS file: " << filename;
    }
  } else {
    switchHdu(fptr, m_hdu_number);
  }

  // maxdim 3, or naxes[2] is left untouched and the depth of a data cube
  // reads back as the 1 it was initialised to
  fits_get_img_param(fptr, 3, &bitpix, &naxis, naxes, &status);
  if (status != 0 || (naxis != 2 && naxis != 3)) {
    char error_message[32];
    fits_get_errstatus(status, error_message);
    throw InvalidHduTypeException()
        << "Can't find 2D image or data cube in FITS file: " << filename << "[" << m_hdu_number << "]"
        << " status: " << status << " = " << error_message;
  }

  m_width = naxes[0];
  m_height = naxes[1];
  m_depth = naxis == 3 ? naxes[2] : 0;

  if (image_type < 0) {
    m_image_type = convertImageType(bitpix);
  }
  else {
    m_image_type = image_type;
  }
}

FitsImageSource::FitsImageSource(const std::string& filename, int width, int height, ImageTile::ImageType image_type,
                                 const std::shared_ptr<CoordinateSystem> coord_system, bool append, bool empty_primary,
                                 std::shared_ptr<FileManager> manager)
    : m_filename(filename)
    , m_file_manager(std::move(manager))
    , m_handler(m_file_manager->getFileHandler(filename))
    , m_width(width)
    , m_height(height)
    , m_image_type(image_type) {

  int status = 0;
  fitsfile* fptr = nullptr;

  if (!append) {
    // delete file if it exists already
    boost::filesystem::remove(m_filename);
  }

  {
    auto acc  = m_handler->getAccessor<FitsFile>(FileHandler::kWrite);
    fptr = acc->m_fd.getFitsFilePtr();

    assert(fptr != nullptr);

    if (empty_primary &&  acc->m_fd.getImageHdus().empty()) {
      fits_create_img(fptr, FLOAT_IMG, 0, nullptr, &status);
      if (status != 0) {
        char error_message[32];
        fits_get_errstatus(status, error_message);
        throw Elements::Exception() << "Can't create empty hdu: " << filename
            << " status: " << status << " = " << error_message;
      }
    }

    long naxes[2] = {width, height};
    fits_create_img(fptr, getImageType(), 2, naxes, &status);

    if (fits_get_hdu_num(fptr, &m_hdu_number) < 0) {
      char error_message[32];
      fits_get_errstatus(status, error_message);
      throw UnknownHduException() << "Can't get the active HDU from the FITS file: " << filename
          << " status: " << status << " = " << error_message;
    }

    int hdutype = 0;
    fits_movabs_hdu(fptr, m_hdu_number, &hdutype, &status);

    // Coordinate systems with no FITS representation (e.g. a GWCS from an ASDF
    // file) don't implement FitsWcsSerializable; the image is written without
    // WCS cards in that case.
    auto serializable = std::dynamic_pointer_cast<const FitsWcsSerializable>(coord_system);

    if (coord_system && !serializable) {
      logger.warn() << "Coordinate system cannot be represented as FITS headers; writing "
          << filename << " without WCS information";
    }

    if (serializable) {
      auto headers = serializable->getFitsHeaders();
      for (const auto& h : headers) {
        std::ostringstream padded_key, serializer;
        padded_key << std::setw(8) << std::left << h.first;

        serializer << padded_key.str() << "= " << std::left << std::setw(70) << h.second;
        auto str = serializer.str();

        fits_update_card(fptr, padded_key.str().c_str(), str.c_str(), &status);
        if (status != 0) {
          char error_message[32];
          fits_get_errstatus(status, error_message);
          throw Elements::Exception() << "Couldn't write the WCS headers: " << filename
              << " status: " << status << " = " << error_message;
        }
      }
    }

    std::vector<char> buffer(width * ImageTile::getTypeSize(image_type));
    for (int i = 0; i < height; i++) {
      long first_pixel[2] = {1, i + 1};
      fits_write_pix(fptr, getDataType(), first_pixel, width, &buffer[0], &status);
    }

    if (status != 0) {
      char error_message[32];
      fits_get_errstatus(status, error_message);
      throw Elements::Exception() << "Couldn't allocate space for new FITS file: " << filename
          << " status: " << status << " = " << error_message;
    }

    acc->m_fd.refresh(); // make sure changes to the file structure are taken into account

  }

  // work around for canonical name bug:
  // our file's canonical name might be wrong if it didn't exist, so we need to make sure we get the correct handler
  // after we created the file

  m_handler = nullptr;
  m_handler = m_file_manager->getFileHandler(filename);
}

std::shared_ptr<ImageTile> FitsImageSource::getImageTile(int x, int y, int width, int height) const {
  auto acc  = m_handler->getAccessor<FitsFile>();
  auto fptr = acc->m_fd.getFitsFilePtr();
  switchHdu(fptr, m_hdu_number);

  auto tile = ImageTile::create(m_image_type, x, y, width, height,
                                std::const_pointer_cast<ImageSource>(shared_from_this()));

  long first_pixel[3] = {x + 1, y + 1, m_current_layer+1};
  long last_pixel[3] = {x + width, y + height, m_current_layer+1};
  long increment[3] = {1, 1, 1};
  int status = 0;

  fits_read_subset(fptr, getDataType(), first_pixel, last_pixel, increment,
                   nullptr, tile->getDataPtr(), nullptr, &status);
  if (status != 0) {
    char error_message[32];
    fits_get_errstatus(status, error_message);
    throw Elements::Exception() << "Error reading image tile from FITS file."
      << " status: " << status << " = " << error_message;
  }

  return tile;
}

void FitsImageSource::saveTile(ImageTile& tile) {
  auto acc  = m_handler->getAccessor<FitsFile>(FileHandler::kWrite);
  auto fptr = acc->m_fd.getFitsFilePtr();
  switchHdu(fptr, m_hdu_number);

  int x = tile.getPosX();
  int y = tile.getPosY();
  int width = tile.getWidth();
  int height = tile.getHeight();

  long first_pixel[2] = {x + 1, y + 1};
  long last_pixel[2] = {x + width, y + height};
  int status = 0;

  fits_write_subset(fptr, getDataType(), first_pixel, last_pixel, tile.getDataPtr(), &status);
  if (status != 0) {
    char error_message[32];
    fits_get_errstatus(status, error_message);
    throw Elements::Exception() << "Error saving image tile to FITS file."
        << " status: " << status << " = " << error_message;
  }
  fits_flush_buffer(fptr, 0, &status);
}

void FitsImageSource::switchHdu(fitsfile *fptr, int hdu_number) const {
  int status = 0;
  int hdu_type = 0;

  fits_movabs_hdu(fptr, hdu_number, &hdu_type, &status);

  if (status != 0) {
    char error_message[32];
    fits_get_errstatus(status, error_message);
    throw UnknownHduException() << "Could not switch to HDU # " << hdu_number << " in file " << m_filename
        << " status: " << status << " = " << error_message;
  }
  if (hdu_type != IMAGE_HDU) {
    throw InvalidHduTypeException() << "Trying to access non-image HDU in file " << m_filename;
  }
}


void FitsImageSource::switchHdu(fitsfile *fptr, const std::string& extname) const {
  int status = 0;

  fits_movnam_hdu(fptr, IMAGE_HDU, const_cast<char *>(extname.c_str()), 0, &status);

  if (status != 0) {
    char error_message[32];
    fits_get_errstatus(status, error_message);
    throw UnknownHduException() << "Could not switch to HDU with EXTNAME " << extname << " in file " << m_filename
        << " status: " << status << " = " << error_message;
  }
}


void FitsImageSource::setLayer(int layer) {
  if (layer < 0 || layer >= std::max(m_depth, 1)) {
    throw Elements::Exception() << "Trying to access an inexistent data cube layer (" << layer << ") in " << m_filename;
  }
  m_current_layer = layer;
}

std::shared_ptr<CoordinateSystem> FitsImageSource::getCoordinateSystem() const {
  int number_of_records = 0;
  auto headers = getFitsHeaders(number_of_records);

  return WCS::fromFitsHeaders(&(*headers)[0], number_of_records);
}


std::unique_ptr<std::vector<char>> FitsImageSource::getFitsHeaders(int& number_of_records) const {
  number_of_records = 0;
  std::string records;

  getMetadata()->forEach([&](const std::string& key, const MetadataEntry& entry) {
    std::string record_string(key);
    if (record_string.size() > 8) {
      throw Elements::Exception() << "FITS keyword longer than 8 characters";
    }
    else if (record_string.size() < 8) {
      record_string += std::string(8 - record_string.size(), ' ');
    }

    if (entry.m_value.type() == typeid(std::string)) {
      record_string += "= '" + VariantCast<std::string>(entry.m_value) + "'";
    }
    else {
      record_string += "= " + VariantCast<std::string>(entry.m_value);
    }

    if (record_string.size() > 80) {
      throw Elements::Exception() << "FITS record longer than 80 characters";
    }


    if (record_string.size() < 80) {
      record_string += std::string(80 - record_string.size(), ' ');
    }

    records += record_string;
    number_of_records++;
    return true;
  });

  std::string record_string("END");
  record_string += std::string(80 - record_string.size(), ' ');
  records += record_string;

  auto buffer = make_unique<std::vector<char>>(records.begin(), records.end());
  buffer->emplace_back(0);
  return buffer;
}

std::shared_ptr<const Metadata> FitsImageSource::getMetadata() const {
  // A copy, not a view: the headers live in a FitsFile owned by the file pool,
  // which may close and reopen the file underneath us.  FITS headers are at most
  // a few hundred entries, so copying them is cheap enough to be worth the
  // lifetime guarantee the interface promises.
  auto acc = m_handler->getAccessor<FitsFile>();
  return std::make_shared<const MapMetadata>(acc->m_fd.getHDUHeaders(m_hdu_number));
}

void FitsImageSource::setMetadata(const std::string& key, const MetadataEntry& value) {
  auto acc  = m_handler->getAccessor<FitsFile>(FileHandler::kWrite);
  auto fptr = acc->m_fd.getFitsFilePtr();
  switchHdu(fptr, m_hdu_number);

  std::ostringstream padded_key, serializer;
  padded_key << std::setw(8) << std::left << key;

  serializer << padded_key.str() << "= " << std::left << std::setw(70)
             << VariantCast<std::string>(value.m_value);
  auto str = serializer.str();

  int status = 0;
  fits_update_card(fptr, padded_key.str().c_str(), str.c_str(), &status);

  if (status != 0) {
    char error_message[32];
    fits_get_errstatus(status, error_message);
    throw Elements::Exception() << "Couldn't write the metadata: " << str
      << " status: " << status << " = " << error_message;
  }

  // update the metadata
  acc->m_fd.getHDUHeaders(m_hdu_number)[key] = value;
}

int FitsImageSource::getDataType() const {
  switch (m_image_type) {
    default:
    case ImageTile::FloatImage:
      return TFLOAT;
    case ImageTile::DoubleImage:
      return TDOUBLE;
    case ImageTile::IntImage:
      return TINT;
    case ImageTile::UIntImage:
      return TUINT;
    case ImageTile::LongLongImage:
      return TLONGLONG;
  }
}

int FitsImageSource::getImageType() const {
  switch (m_image_type) {
    default:
    case ImageTile::FloatImage:
      return FLOAT_IMG;
    case ImageTile::DoubleImage:
      return DOUBLE_IMG;
    case ImageTile::IntImage:
      return LONG_IMG;
    case ImageTile::UIntImage:
      return ULONG_IMG;
    case ImageTile::LongLongImage:
      return LONGLONG_IMG;
  }
}
//FIXME add missing types


std::shared_ptr<FileManager> FitsImageSource::getFileManager(unsigned int max_open_files) {
  if (!s_file_manager) {
    logger.info() << "Creating shared LRUFileManager with limit of " << max_open_files << " open files.";
    s_file_manager = std::make_shared<Euclid::FilePool::LRUFileManager>(max_open_files);
  }
  return s_file_manager;
}

std::shared_ptr<FileManager> FitsImageSource::s_file_manager = nullptr;

}  // namespace SourceXtractor

