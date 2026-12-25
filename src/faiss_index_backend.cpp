#include "faiss_index_backend.h"
#include "engine.h"
#include <faiss/impl/IDSelector.h>
#include <algorithm>
#include <cctype>
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <unordered_set>

namespace {

bool is_valid_instrument(const std::string &instrument) {
  bool has_non_space = false;
  for (unsigned char ch : instrument) {
    if (ch == ',' || ch == '\n' || ch == '\r') {
      return false;
    }
    if (!std::isspace(ch)) {
      has_non_space = true;
    }
  }
  return has_non_space;
}

void strip_trailing_cr(std::string &s) {
  if (!s.empty() && s.back() == '\r') {
    s.pop_back();
  }
}

std::string trim_copy(const std::string &s) {
  size_t start = 0;
  while (start < s.size() &&
         std::isspace(static_cast<unsigned char>(s[start]))) {
    ++start;
  }
  size_t end = s.size();
  while (end > start &&
         std::isspace(static_cast<unsigned char>(s[end - 1]))) {
    --end;
  }
  return s.substr(start, end - start);
}

std::string normalize_instrument_key(const std::string &s) {
  std::string trimmed = trim_copy(s);
  for (char &ch : trimmed) {
    ch = static_cast<char>(std::toupper(static_cast<unsigned char>(ch)));
  }
  return trimmed;
}

bool equals_ignore_case_trimmed(const std::string &a, const std::string &b) {
  std::string ta = trim_copy(a);
  std::string tb = trim_copy(b);
  if (ta.size() != tb.size()) {
    return false;
  }
  for (size_t i = 0; i < ta.size(); ++i) {
    if (std::tolower(static_cast<unsigned char>(ta[i])) !=
        std::tolower(static_cast<unsigned char>(tb[i]))) {
      return false;
    }
  }
  return true;
}

bool is_self_match(const WindowMetadata &meta, const QueryExclusion &exclude) {
  std::string ex_inst = trim_copy(exclude.instrument);
  if (ex_inst.empty()) {
    return false;
  }
  if (!equals_ignore_case_trimmed(meta.instrument, ex_inst)) {
    return false;
  }

  std::string ex_start = trim_copy(exclude.start_date);
  std::string ex_end = trim_copy(exclude.end_date);
  if (ex_start.empty() && ex_end.empty()) {
    return true;
  }
  if (!ex_start.empty() && !ex_end.empty()) {
    return meta.start_date <= ex_end && meta.end_date >= ex_start;
  }
  if (!ex_start.empty()) {
    return meta.end_date >= ex_start;
  }
  return meta.start_date <= ex_end;
}

} // namespace

void FaissIndexBackend::build_index(
    const std::vector<std::vector<float>> &feature_series,
    const std::vector<RowMetadata> &metadata, int window_size,
    const std::string &instrument) {
  if (!is_valid_instrument(instrument)) {
    throw std::invalid_argument(
        "Instrument must be a non-empty string without commas or newlines");
  }
  if (window_size <= 0) {
    throw std::invalid_argument("window_size must be positive");
  }
  if (feature_series.empty())
    return;
  const int D = window_size * static_cast<int>(feature_series.size());

  if (index && index->d != D) {
    throw std::invalid_argument(
        "Index dimension mismatch when appending to existing index");
  }

  // 1. Preprocessing: Extract and Normalize all index patterns
  auto patterns_to_index =
      extract_and_normalize_multivariate_patterns(feature_series, window_size);

  size_t num_patterns = patterns_to_index.size();

  if (num_patterns == 0) {
    std::cerr << "Error: Not enough raw data to create any index patterns."
              << std::endl;
    return;
  }

  // 2. Create the Index using std::make_unique (L2 distance, Flat storage) if it doesn't exist
  if (!index) {
    index = std::make_unique<faiss::IndexFlatL2>(D);
    metadata_store.clear();
  }

  // 3. Prepare data for FAISS (Flatten the 2D vector into a 1D array)
  std::vector<float> all_data;
  all_data.reserve(num_patterns * D);

  for (size_t i = 0; i < patterns_to_index.size(); ++i) {
    const auto &pattern = patterns_to_index[i];
    if (pattern.size() != static_cast<size_t>(D))
      continue;
    all_data.insert(all_data.end(), pattern.begin(), pattern.end());

    // Store metadata for this window
    // Window `i` in `patterns_to_index` corresponds to raw_prices from `i` to
    // `i + window_size - 1`
    if (i + window_size - 1 < metadata.size()) {
      WindowMetadata win_meta;
      win_meta.instrument = instrument;
      win_meta.start_date = metadata[i].timestamp;
      win_meta.end_date = metadata[i + window_size - 1].timestamp;
      metadata_store.push_back(win_meta);
    }
  }

  // 4. Add vectors to the index
  index->add(all_data.size() / D, all_data.data());

  // Handle case where we skipped patterns
  if (metadata_store.size() != static_cast<size_t>(index->ntotal)) {
    std::cerr << "Warning: Metadata count (" << metadata_store.size()
              << ") does not match index count (" << index->ntotal << ")."
              << std::endl;
  }

  std::cout << "Indexing complete. Total vectors indexed: " << index->ntotal
            << std::endl;
}

void FaissIndexBackend::save_index(const std::string &index_path) {
  if (!index) {
    std::cerr << "Error: No index to save. Build an index first." << std::endl;
    return;
  }

  try {
    faiss::write_index(index.get(), index_path.c_str());
    std::cout << "Successfully saved FAISS index to " << index_path
              << std::endl;

    // Save v2 metadata
    std::string meta_path = index_path + ".meta";
    std::ofstream meta_file(meta_path);
    if (meta_file.is_open()) {
      meta_file << "v2\n";
      for (const auto &meta : metadata_store) {
        meta_file << meta.instrument << "," << meta.start_date << ","
                  << meta.end_date << "\n";
      }
      std::cout << "Successfully saved metadata to " << meta_path << std::endl;
    } else {
      std::cerr << "Error: Could not open metadata file for writing: "
                << meta_path << std::endl;
    }

  } catch (const faiss::FaissException &ex) {
    std::cerr << "Error saving FAISS index: " << ex.what() << std::endl;
  }
}

void FaissIndexBackend::load_index(const std::string &index_path,
                                   int window_size) {
  try {
    if (window_size <= 0) {
      std::cerr << "Error: Invalid window size (" << window_size << ")."
                << std::endl;
      index.reset();
      metadata_store.clear();
      return;
    }

    faiss::Index *raw_index = faiss::read_index(index_path.c_str());

    if (raw_index->d % window_size != 0) {
      std::cerr << "Error: Loaded index dimension (" << raw_index->d
                << ") is not a multiple of window size (" << window_size << ")."
                << std::endl;
      delete raw_index;
      index.reset();
      metadata_store.clear();
      return;
    }

    // We assume the stored index is a FlatL2. We could dynamic_cast if more
    // types are supported.
    auto *typed_index = dynamic_cast<faiss::IndexFlatL2 *>(raw_index);
    if (!typed_index) {
      std::cerr << "Error: Loaded index is not an IndexFlatL2." << std::endl;
      delete raw_index;
      index.reset();
      metadata_store.clear();
      return;
    }

    // Transfer ownership
    index.reset(typed_index);
    std::cout << "Successfully loaded FAISS index with " << index->ntotal
              << " vectors." << std::endl;

    // Load v2 metadata
    metadata_store.clear();
    std::string meta_path = index_path + ".meta";
    std::ifstream meta_file(meta_path);
    if (!meta_file.is_open()) {
      std::cerr << "Error: Index metadata is missing v2 header; rebuild the "
                   "index with pre_index.py."
                << std::endl;
      index.reset();
      metadata_store.clear();
      return;
    }

    std::string header_line;
    if (!std::getline(meta_file, header_line)) {
      std::cerr << "Error: Index metadata is missing v2 header; rebuild the "
                   "index with pre_index.py."
                << std::endl;
      index.reset();
      metadata_store.clear();
      return;
    }
    strip_trailing_cr(header_line);
    if (header_line != "v2") {
      std::cerr << "Error: Index metadata is missing v2 header; rebuild the "
                   "index with pre_index.py."
                << std::endl;
      index.reset();
      metadata_store.clear();
      return;
    }

    std::string line;
    while (std::getline(meta_file, line)) {
      strip_trailing_cr(line);
      if (line.empty()) {
        continue;
      }
      size_t first_comma = line.find(',');
      size_t second_comma = (first_comma != std::string::npos)
                                ? line.find(',', first_comma + 1)
                                : std::string::npos;
      if (first_comma == std::string::npos ||
          second_comma == std::string::npos ||
          line.find(',', second_comma + 1) != std::string::npos) {
        std::cerr << "Error: Malformed v2 metadata line in " << meta_path
                  << "; rebuild the index with pre_index.py." << std::endl;
        index.reset();
        metadata_store.clear();
        return;
      }
      WindowMetadata meta;
      meta.instrument = line.substr(0, first_comma);
      meta.start_date =
          line.substr(first_comma + 1, second_comma - first_comma - 1);
      meta.end_date = line.substr(second_comma + 1);
      metadata_store.push_back(meta);
    }

    if (metadata_store.size() != static_cast<size_t>(index->ntotal)) {
      std::cerr << "Error: Loaded metadata count (" << metadata_store.size()
                << ") does not match index count (" << index->ntotal
                << "); rebuild the index with pre_index.py." << std::endl;
      index.reset();
      metadata_store.clear();
      return;
    }

    std::cout << "Successfully loaded " << metadata_store.size()
              << " metadata entries." << std::endl;

  } catch (const faiss::FaissException &ex) {
    std::cerr << "Error loading FAISS index: " << ex.what() << std::endl;
    index.reset();
    metadata_store.clear();
  }
}

std::vector<SearchResult> FaissIndexBackend::search(
    const std::vector<std::vector<float>> &raw_query_series, int k_neighbors,
    int window_size) {
  return search(raw_query_series, k_neighbors, window_size, QueryFilter{});
}

std::vector<SearchResult> FaissIndexBackend::search(
    const std::vector<std::vector<float>> &raw_query_series, int k_neighbors,
    int window_size, const QueryExclusion &exclude) {
  QueryFilter filter;
  filter.exclude = exclude;
  return search(raw_query_series, k_neighbors, window_size, filter);
}

namespace {

struct MetadataFilterSelector : public faiss::IDSelector {
  const std::vector<WindowMetadata> &metadata_store;
  const QueryExclusion &exclude;
  bool has_exclusion;
  const std::unordered_set<std::string> &allowed_set;
  bool has_allowlist;

  MetadataFilterSelector(const std::vector<WindowMetadata> &meta,
                         const QueryExclusion &excl, bool has_excl,
                         const std::unordered_set<std::string> &allowed,
                         bool has_allow)
      : metadata_store(meta), exclude(excl), has_exclusion(has_excl),
        allowed_set(allowed), has_allowlist(has_allow) {}

  bool is_member(faiss::idx_t id) const final {
    if (id < 0 || static_cast<size_t>(id) >= metadata_store.size()) {
      return false;
    }
    const WindowMetadata &meta = metadata_store[static_cast<size_t>(id)];
    if (has_allowlist) {
      if (allowed_set.find(normalize_instrument_key(meta.instrument)) ==
          allowed_set.end()) {
        return false;
      }
    }
    if (has_exclusion && is_self_match(meta, exclude)) {
      return false;
    }
    return true;
  }
};

} // namespace

std::vector<SearchResult> FaissIndexBackend::search(
    const std::vector<std::vector<float>> &raw_query_series, int k_neighbors,
    int window_size, const QueryFilter &filter) {
  if (raw_query_series.empty() || window_size <= 0 || k_neighbors <= 0)
    return {};

  std::vector<SearchResult> results;

  if (!index || index->ntotal == 0) {
    std::cerr << "Error: Invalid or empty index." << std::endl;
    return results;
  }

  for (const auto &series : raw_query_series) {
    if (series.size() != static_cast<size_t>(window_size)) {
      std::cerr << "Error: Query feature length (" << series.size()
                << ") does not match window_size (" << window_size << ")."
                << std::endl;
      return results;
    }
  }

  const size_t expected_dim =
      static_cast<size_t>(window_size) * raw_query_series.size();
  if (expected_dim != static_cast<size_t>(index->d)) {
    std::cerr << "Error: Query dimension (" << expected_dim
              << ") does not match index dimension (" << index->d << ")."
              << std::endl;
    return results;
  }
  const int D = static_cast<int>(expected_dim);

  // 1. Preprocessing: Normalize the raw query pattern
  std::vector<float> query_pattern;
  query_pattern.reserve(D);
  for (const auto &series : raw_query_series) {
    auto norm_window = normalize_window(series);
    query_pattern.insert(query_pattern.end(), norm_window.begin(),
                         norm_window.end());
  }

  // 2. Single-pass filtered FAISS search using IDSelector
  const faiss::idx_t ntotal = index->ntotal;
  const faiss::idx_t max_faiss_k = std::min<faiss::idx_t>(
      ntotal, static_cast<faiss::idx_t>(std::numeric_limits<int>::max()));
  const int k = static_cast<int>(
      std::min<faiss::idx_t>(max_faiss_k, static_cast<faiss::idx_t>(k_neighbors)));

  const bool has_exclusion = !trim_copy(filter.exclude.instrument).empty();
  std::unordered_set<std::string> allowed_set;
  for (const auto &inst : filter.allowed_instruments) {
    std::string norm = normalize_instrument_key(inst);
    if (!norm.empty()) {
      allowed_set.insert(std::move(norm));
    }
  }
  const bool has_allowlist = !filter.allowed_instruments.empty();
  if (has_allowlist && allowed_set.empty()) {
    return results;
  }

  std::vector<faiss::idx_t> I(k, -1);
  std::vector<float> D_dist(k, 0.0f);

  if (!has_exclusion && !has_allowlist) {
    index->search(1, query_pattern.data(), k, D_dist.data(), I.data());
  } else {
    MetadataFilterSelector selector(metadata_store, filter.exclude,
                                    has_exclusion, allowed_set, has_allowlist);
    faiss::SearchParameters params;
    params.sel = &selector;
    index->search(1, query_pattern.data(), k, D_dist.data(), I.data(), &params);
  }

  results.reserve(static_cast<size_t>(k));
  for (int i = 0; i < k; ++i) {
    if (I[i] < 0) {
      continue;
    }
    SearchResult res;
    res.distance = D_dist[i];
    res.confidence_score = compute_confidence_score(D_dist[i], (float)D);
    res.index = static_cast<long>(I[i]);
    if (static_cast<size_t>(I[i]) < metadata_store.size()) {
      res.metadata = metadata_store[static_cast<size_t>(I[i])];
    } else {
      res.metadata = {"UNKNOWN", "UNKNOWN", "UNKNOWN"};
    }
    results.push_back(std::move(res));
  }

  return results;
}
