import json
from neo4j import GraphDatabase

class Neo4jImporter:
    def __init__(self, uri, user, password):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def close(self):
        self.driver.close()

    @staticmethod
    def _parse_attributes(attr_list):
        if not isinstance(attr_list, list) or len(attr_list) % 2 != 0:
            return {}
        return {attr_list[i]: attr_list[i+1] for i in range(0, len(attr_list), 2)}

    def add_triple(self, triple_data, skip_on_invalid=True):
        label_a = triple_data.get("entity_a", "").strip()
        instance_a = triple_data.get("instance_a", "").strip()
        if not instance_a:
            print(f"⚠️ 跳过：instance_a 为空，数据: {triple_data}")
            return False

        label_b = triple_data.get("entity_b", "").strip()
        instance_b = triple_data.get("instance_b", "").strip()
        if not instance_b:
            print(f"⚠️ 跳过：instance_b 为空，数据: {triple_data}")
            return False

        relation = triple_data.get("relation", "").strip()
        if not relation:
            print(f"⚠️ 跳过：relation 为空，数据: {triple_data}")
            return False

        if not label_a:
            label_a = "Unknown"
        if not label_b:
            label_b = "Unknown"

        attrs_a = self._parse_attributes(triple_data.get("attributes_a", []))
        attrs_b = self._parse_attributes(triple_data.get("attributes_b", []))

        try:
            with self.driver.session() as session:
                session.execute_write(
                    self._add_triple_tx,
                    label_a, instance_a, attrs_a,
                    relation,
                    label_b, instance_b, attrs_b
                )
            return True
        except Exception as e:
            print(f"❌ 导入失败：{e} | 数据: {triple_data}")
            if not skip_on_invalid:
                raise
            return False

    @staticmethod
    def _add_triple_tx(tx, label_a, name_a, props_a, rel_type, label_b, name_b, props_b):
        # 清洗特殊符号，防止语法错误
        safe_label_a = label_a.replace('`', '').strip()
        safe_label_b = label_b.replace('`', '').strip()
        safe_rel_type = rel_type.replace('`', '').strip()

        if not safe_label_a or not safe_label_b or not safe_rel_type:
            raise ValueError(
                f"标签或关系名称为空: label_a='{safe_label_a}', label_b='{safe_label_b}', rel_type='{safe_rel_type}'"
            )

        # 使用参数化标签 + MERGE关系，避免重复创建边
        cypher = f"""
        MERGE (a:`{safe_label_a}` {{name: $name_a}}) SET a += $props_a
        MERGE (b:`{safe_label_b}` {{name: $name_b}}) SET b += $props_b
        MERGE (a)-[r:`{safe_rel_type}`]->(b)
        RETURN a,b,r
        """
        tx.run(
            cypher,
            name_a=name_a,
            props_a=props_a,
            name_b=name_b,
            props_b=props_b
        )

    def import_from_json(self, json_file_path, skip_on_invalid=True):
        with open(json_file_path, 'r', encoding='utf-8') as f:
            triples = json.load(f)

        if not isinstance(triples, list):
            raise ValueError("JSON 文件必须包含数组")

        total = len(triples)
        success_count = 0
        for idx, triple in enumerate(triples, 1):
            if self.add_triple(triple, skip_on_invalid=skip_on_invalid):
                success_count += 1
            if idx % 100 == 0 or idx == total:
                print(f"进度: {idx}/{total} 条处理完成，成功 {success_count} 条")

        print(f"✅ 导入完成，共处理 {total} 条，成功 {success_count} 条，失败 {total - success_count} 条")


if __name__ == "__main__":

    NEO4J_URI = "neo4j://127.0.0.1:7687"
    NEO4J_USER = "neo4j"
    NEO4J_PASSWORD = "YOUR_NEO4J_PASSWORD" # 这里填你Neo4j真实密码
    JSON_FILE_PATH = r"../../data/machine-extraction/result_final.json"

    # 先判断数据库是否能连通
    try:
        importer = Neo4jImporter(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)
        print("✅ Neo4j 连接成功，开始导入数据...")
        importer.import_from_json(JSON_FILE_PATH, skip_on_invalid=True)
    except Exception as conn_err:
        print(f"❌ 数据库连接失败：{conn_err}")
        print("排查方案：1.启动Neo4j数据库 2.核对账号密码 3.确认端口7687")
    finally:
        if 'importer' in locals():
            importer.close()