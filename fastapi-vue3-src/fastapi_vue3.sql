/*
 Navicat Premium Data Transfer

 Source Server         : localhost_3306
 Source Server Type    : MySQL
 Source Server Version : 80406
 Source Host           : localhost:3306
 Source Schema         : fastapi_vue3

 Target Server Type    : MySQL
 Target Server Version : 80406
 File Encoding         : 65001

 Date: 07/01/2026 16:48:23
*/

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- ----------------------------
-- Table structure for student
-- ----------------------------
DROP TABLE IF EXISTS `student`;
CREATE TABLE `student`  (
  `id` int NOT NULL AUTO_INCREMENT COMMENT 'ID',
  `no` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL COMMENT '学号',
  `name` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL COMMENT '姓名',
  `clazz` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL COMMENT '班级',
  `major` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL COMMENT '专业',
  `college` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL COMMENT '学院',
  `phone` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL COMMENT '手机',
  `email` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL COMMENT '邮箱',
  `address` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL COMMENT '地址',
  PRIMARY KEY (`id`) USING BTREE
) ENGINE = InnoDB AUTO_INCREMENT = 29 CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '学生信息' ROW_FORMAT = Dynamic;

-- ----------------------------
-- Records of student
-- ----------------------------
INSERT INTO `student` VALUES (1, '20231001', '青哥哥真帅', '计科1班', '计算机科学与技术', '计算机学院', '13699885599', 'qgg@163.com', '安徽合肥');
INSERT INTO `student` VALUES (2, '20231002', '张三', '计科1班', '计算机科学与技术', '计算机学院', '13800138001', 'zhangsan@163.com', '北京海淀');
INSERT INTO `student` VALUES (3, '20231003', '李四', '计科2班', '计算机科学与技术', '计算机学院', '13800138002', 'lisi@163.com', '上海浦东');
INSERT INTO `student` VALUES (4, '20231004', '王五', '软件1班', '软件工程', '计算机学院', '13800138003', 'wangwu@163.com', '广东深圳');
INSERT INTO `student` VALUES (5, '20231005', '赵六', '软件1班', '软件工程', '计算机学院', '13800138004', 'zhaoliu@163.com', '浙江杭州');
INSERT INTO `student` VALUES (6, '20231006', '钱七', '网络1班', '网络工程', '计算机学院', '13800138005', 'qianqi@163.com', '江苏南京');
INSERT INTO `student` VALUES (7, '20231007', '孙八', '网络1班', '网络工程', '计算机学院', '13800138006', 'sunba@163.com', '四川成都');
INSERT INTO `student` VALUES (8, '20231008', '周九', '数据1班', '数据科学', '计算机学院', '13800138007', 'zhoujiu@163.com', '湖北武汉');
INSERT INTO `student` VALUES (9, '20231009', '吴十', '数据1班', '数据科学', '计算机学院', '13800138008', 'wushi@163.com', '陕西西安');
INSERT INTO `student` VALUES (10, '20231010', '郑十一', '计科3班', '计算机科学与技术', '计算机学院', '13800138009', 'zhengshiyi@163.com', '重庆渝中');
INSERT INTO `student` VALUES (11, '20231011', '王小明', '软件2班', '软件工程', '计算机学院', '13800138010', 'wangxiaoming@163.com', '湖南长沙');
INSERT INTO `student` VALUES (12, '20231012', '李晓红', '计科1班', '计算机科学与技术', '计算机学院', '13800138011', 'lixiaohong@163.com', '山东济南');
INSERT INTO `student` VALUES (13, '20231013', '张伟', '网络2班', '网络工程', '计算机学院', '13800138012', 'zhangwei@163.com', '福建厦门');
INSERT INTO `student` VALUES (14, '20231014', '刘芳', '软件3班', '软件工程', '计算机学院', '13800138013', 'liufang@163.com', '辽宁沈阳');
INSERT INTO `student` VALUES (15, '20231015', '陈明', '数据2班', '数据科学', '计算机学院', '13800138014', 'chenming@163.com', '河南郑州');
INSERT INTO `student` VALUES (16, '20231016', '杨帆', '计科2班', '计算机科学与技术', '计算机学院', '13800138015', 'yangfan@163.com', '安徽芜湖');
INSERT INTO `student` VALUES (17, '20231017', '黄蓉', '软件1班', '软件工程', '计算机学院', '13800138016', 'huangrong@163.com', '江西南昌');
INSERT INTO `student` VALUES (18, '20231018', '周杰', '网络1班', '网络工程', '计算机学院', '13800138017', 'zhoujie@163.com', '云南昆明');
INSERT INTO `student` VALUES (19, '20231019', '吴刚', '数据1班', '数据科学', '计算机学院', '13800138018', 'wugang@163.com', '广西南宁');
INSERT INTO `student` VALUES (20, '20231020', '郑爽', '计科3班', '计算机科学与技术', '计算机学院', '13800138019', 'zhengshuang@163.com', '贵州贵阳');
INSERT INTO `student` VALUES (21, '20231021', '王磊', '软件2班', '软件工程', '计算机学院', '13800138020', 'wanglei@163.com', '山西太原');

SET FOREIGN_KEY_CHECKS = 1;
