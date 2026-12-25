#pragma once
#include "csv_parser.h"
#include <memory>
#include <string>
#include <vector>

using FaissSearchResults = std::pair<std::vector<float>, std::vector<long>>;

struct WindowMetadata {
  std::string instrument;
  std::string start_date;
  std::string end_date;
};

struct QueryExclusion {
  std::string instrument; // Empty = no exclusion; compared case-insensitively after trim
  std::string start_date; // Inclusive ISO "YYYY-MM-DD"
  std::string end_date;   // Inclusive ISO "YYYY-MM-DD"
};

struct QueryFilter {
  QueryExclusion exclude;
  // Empty = search all indexed instruments; non-empty = restrict matches to these
  // instruments (compared case-insensitively after trim).
  std::vector<std::string> allowed_instruments;
};

struct SearchResult {
  float distance;
  float confidence_score; // Normalized similarity: 100% = perfect match, 0% =
                          // no match
  long index;
  WindowMetadata metadata;
};

class IndexBackend {
public:
  virtual ~IndexBackend() = default;

  // Build an index from raw, continuous expected variable arrays and associated
  // metadata
  virtual void
  build_index(const std::vector<std::vector<float>> &feature_series,
              const std::vector<RowMetadata> &metadata, int window_size,
              const std::string &instrument) = 0;

  // Persist the current index to disk
  virtual void save_index(const std::string &index_path) = 0;

  // Load a persisted index from disk
  virtual void load_index(const std::string &index_path, int window_size) = 0;

  // Search the index with raw multi-series query patterns
  virtual std::vector<SearchResult>
  search(const std::vector<std::vector<float>> &query_series, int k_neighbors,
         int window_size) = 0;

  virtual std::vector<SearchResult>
  search(const std::vector<std::vector<float>> &query_series, int k_neighbors,
         int window_size, const QueryExclusion &exclude) {
    (void)exclude;
    return search(query_series, k_neighbors, window_size);
  }

  virtual std::vector<SearchResult>
  search(const std::vector<std::vector<float>> &query_series, int k_neighbors,
         int window_size, const QueryFilter &filter) {
    return search(query_series, k_neighbors, window_size, filter.exclude);
  }
};
