// Legacy compatibility re-exports — storage is now unified in localDataStore.ts
export type { DatasetInfo as StoredDataset } from '../types';
export {
  listDatasets as getAllDatasets,
  getDatasetMeta as getDataset,
  deleteDataset,
  loadReadingsByDataset,
  buildDatasetInfo,
  saveCompleteDataset,
} from '../services/localDataStore';
