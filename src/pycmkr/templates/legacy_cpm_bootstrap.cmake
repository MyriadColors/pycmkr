set(CPM_SOURCE_LOCATION "${CMAKE_CURRENT_LIST_DIR}/cmake/CPM.cmake")
if(NOT EXISTS "${CPM_SOURCE_LOCATION}")
  set(CPM_SOURCE_LOCATION "$ENV{HOME}/.cache/CPM/CPM.cmake")
endif()
if(NOT EXISTS "${CPM_SOURCE_LOCATION}")
  file(DOWNLOAD https://github.com/cpm-cmake/CPM.cmake/releases/latest/download/CPM.cmake
       "${CPM_SOURCE_LOCATION}")
endif()
include("${CPM_SOURCE_LOCATION}")

